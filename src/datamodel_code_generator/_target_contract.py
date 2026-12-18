"""Immutable values that bind target operations to emitted models, without a parser or model graph."""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, NewType, TypeAlias, TypeVar, get_args

from datamodel_code_generator._all_or_none import all_or_none
from datamodel_code_generator._runtime.model_codecs.media import is_token
from datamodel_code_generator._runtime.model_codecs.parameters import ParameterLocation
from datamodel_code_generator.enums import OpenAPIVersion
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence
    from decimal import Decimal

    from datamodel_code_generator._container_kinds import ContainerSlot
    from datamodel_code_generator._generation_contract import AttemptId
    from datamodel_code_generator._python_type_binding import BoundPythonType
    from datamodel_code_generator._runtime.model_codecs.media import LexicalKind
    from datamodel_code_generator._site_facts import Projection, TypeUseRole
    from datamodel_code_generator._target_naming import TargetNames
    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.types import DataType

SchemeT = TypeVar("SchemeT")
SourceDocumentId = NewType("SourceDocumentId", int)
GraphObjectId = NewType("GraphObjectId", int)
SymbolId = NewType("SymbolId", int)


@dataclass(frozen=True, slots=True)
class FieldSlot:
    """Identify an actual declaring field independently from inheriting consumers."""

    attempt: AttemptId
    symbol: SymbolId
    field: GraphObjectId
    index: int
    name: str


Direction: TypeAlias = Literal["request", "response", "neutral"]
MessageCodec: TypeAlias = Literal["json", "utf8", "bytes", "event"]


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """Identify a document read by the actual loader within one attempt."""

    id: SourceDocumentId
    uri: str


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """Keep an original declaration or use pointer separate from model names."""

    document: SourceDocumentId
    pointer: str
    role: Literal["declaration", "use", "schema"]

    def child(self, token: str) -> SourceLocation:
        """Return the location of a keyword's value below this one."""
        return dataclasses.replace(self, pointer=f"{self.pointer}/{token}")


@dataclass(frozen=True, slots=True)
class DeclarationId:
    """Identify the actual declaration, including its declaring document."""

    location: SourceLocation


@dataclass(frozen=True, slots=True)
class OperationId:
    """Identify an operation by its root use site, retaining callback ancestry."""

    use_site: SourceLocation
    kind: Literal["path", "webhook", "callback", "channel"]
    parent: OperationId | None = None
    callback_expression: SourceLocation | None = None


@dataclass(frozen=True, slots=True)
class TypeUseId:
    """Distinguish source occurrences even when their final Python type is shared."""

    owner: OperationId | SourceLocation
    role: TypeUseRole
    use_site: SourceLocation
    schema_site: SourceLocation
    declaration: DeclarationId
    direction: Direction
    projection: Projection = "value"
    location: str | None = None
    name: str | None = None
    status: str | None = None
    media: str | None = None


@dataclass(frozen=True, slots=True)
class LiteralScalar:
    """Retain a builtin literal's exact type, including the bool/int distinction."""

    kind: Literal["none", "bool", "int", "float", "str", "bytes", "decimal"]
    value: bool | int | float | str | bytes | Decimal | None


@dataclass(frozen=True, slots=True)
class LiteralSequence:
    """Freeze a literal container without conflating its Python constructor."""

    kind: Literal["list", "tuple", "set", "frozenset"]
    items: tuple[FrozenLiteral, ...]


@dataclass(frozen=True, slots=True)
class LiteralMapping:
    """Keep ordered literal key/value pairs without retaining a mutable mapping."""

    entries: tuple[tuple[FrozenLiteral, FrozenLiteral], ...]


FrozenLiteral: TypeAlias = LiteralScalar | LiteralSequence | LiteralMapping


def literal_fact(facts: Iterable[tuple[str, FrozenLiteral]], name: str) -> FrozenLiteral | None:
    """Return the first fact recorded under a name, as recorded."""
    return next((value for key, value in facts if key == name), None)


def scalar_fact(facts: Iterable[tuple[str, FrozenLiteral]], name: str) -> object:
    """Return the value of the first scalar fact recorded under a name."""
    return next((value.value for key, value in facts if key == name and isinstance(value, LiteralScalar)), None)


def literal_text(value: object) -> str | None:
    """Return the text a recorded literal holds: the value of a string scalar, or None for any other literal."""
    return value.value if isinstance(value, LiteralScalar) and isinstance(value.value, str) else None


@dataclass(frozen=True, slots=True)
class SourceExpression:
    """Retain unexecuted source explicitly supplied by an existing code producer."""

    text: str


@dataclass(frozen=True, slots=True)
class ImportedExpression:
    """Preserve an existing runtime expression's import identity and source parts."""

    import_: Import
    prefix: str
    suffix: str


TypeArgument: TypeAlias = FrozenLiteral | SourceExpression | ImportedExpression
HintPart: TypeAlias = "str | SymbolId | Import"


@dataclass(frozen=True, slots=True)
class HintText:
    """One spelling of a model type: its text, with each generated model and imported name left for a module to name.

    A part is text, a generated symbol, or an imported name by its identity. `imports` are the names the text spells
    as they are, such as the typing constructs the model generator writes.
    """

    parts: tuple[HintPart, ...]
    imports: tuple[Import, ...] = ()


@dataclass(frozen=True, slots=True)
class ModelHint:
    """A model type as the model generator spells it.

    `annotation` validates like the model's own annotation, and `static` is what type checkers read: a constrained
    scalar as its base type, and a union without its discriminator.
    """

    annotation: HintText
    static: HintText


@dataclass(frozen=True, slots=True)
class GeneratedSymbolType:
    """Stop traversal of generated model references at the final symbol identity."""

    symbol: SymbolId


BuiltinName: TypeAlias = Literal[
    "bool", "bytes", "complex", "float", "int", "str", "object", "list", "set", "frozenset", "dict", "tuple"
]


@dataclass(frozen=True, slots=True)
class BuiltinType:
    """Name one recognized Python builtin independently of its rendered spelling."""

    name: BuiltinName


@dataclass(frozen=True, slots=True)
class NoneType:
    """Represent the null type without confusing it with unavailable projection."""


@dataclass(frozen=True, slots=True)
class ImportedType:
    """Keep the actual immutable Import, including independent alias ownership."""

    import_: Import
    qualified_suffix: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BoundType:
    """Reuse an existing immutable semantic Python annotation without reparsing it."""

    binding: BoundPythonType
    hint: ModelHint | None = dataclasses.field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class GenericType:
    """Preserve ordered container arguments and fixed versus variadic tuple shape.

    `slot` is the container slot whose class `base` writes, decided from the container's kind before any import
    override moves where `base` is imported from; None for a fixed tuple or any other generic type. `given` is the
    container class an `x-python-type` gives the container (`DataType.given_container`), which `base` is, written
    around the slot's arguments: a `variadic` tuple writes `...` after its one item type.
    """

    base: TypeView
    arguments: tuple[TypeView, ...]
    tuple_form: Literal["not_tuple", "fixed", "variadic"] = "not_tuple"
    hint: ModelHint | None = dataclasses.field(default=None, compare=False, repr=False)
    slot: ContainerSlot | None = dataclasses.field(default=None, repr=False)
    given: str | None = dataclasses.field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class UnionDiscriminator:
    """The discriminator a union's schema declares: its wire property, and the tags the model reads for each variant.

    A variant is named by the path of the schema its model is generated from, as `FinalModelSymbol.source` holds it.
    """

    property_name: str
    variants: tuple[tuple[str, tuple[str | int | bool, ...]], ...]


@dataclass(frozen=True, slots=True)
class UnionType:
    """Retain the final engine's ordered member types and ordering policy, and the discriminator its schema declares.

    The discriminator is metadata of this occurrence, so it takes no part in comparing types. `tag` is the property
    the model's own annotation discriminates the members by, as Pydantic's `Field(discriminator=...)` does; such a
    union validates differently, so it is a type of its own and is never merged into an enclosing union.
    `member_discriminators` holds, for each member a nested union merged in, the discriminator that nested union
    declares: metadata too, which tells the members apart where the union declares none of its own.
    """

    members: tuple[TypeView, ...]
    preserve_order: bool
    discriminator: UnionDiscriminator | None = dataclasses.field(default=None, compare=False)
    hint: ModelHint | None = dataclasses.field(default=None, compare=False, repr=False)
    tag: str | None = None
    member_discriminators: tuple[tuple[TypeView, UnionDiscriminator], ...] = dataclasses.field(
        default=(), compare=False, repr=False
    )


@dataclass(frozen=True, slots=True)
class GeneratedEnumMember:
    """Bind an actual enum member field to its final declaring symbol."""

    symbol: SymbolId
    field: GraphObjectId
    name: str


@dataclass(frozen=True, slots=True)
class LiteralType:
    """Keep type-sensitive literals and actual enum member identities."""

    values: tuple[LiteralScalar | GeneratedEnumMember, ...]
    hint: ModelHint | None = dataclasses.field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class ConstructorType:
    """Preserve a constrained scalar: its constructor or metadata class, its actual ordered arguments, and its base.

    `base` is the scalar type the constraints apply to, as the model generator reads it for a constrained scalar:
    `int` for `conint`, `str` for `constr` and for a string annotated with `StringConstraints`.
    """

    callable: ImportedType
    keywords: tuple[tuple[str, TypeArgument], ...]
    hint: ModelHint | None = dataclasses.field(default=None, compare=False, repr=False)
    base: BuiltinType | ImportedType | None = None


TypeView: TypeAlias = (
    GeneratedSymbolType
    | BuiltinType
    | NoneType
    | ImportedType
    | BoundType
    | GenericType
    | UnionType
    | LiteralType
    | ConstructorType
)


TypeProjectionReason: TypeAlias = Literal[
    "BND_TYPE_EXPRESSION_UNSUPPORTED",
    "BND_SYMBOL_NOT_EMITTED",
    "BND_UNRESOLVED_REFERENCE",
    "BND_AMBIGUOUS_REPLACEMENT",
]


@dataclass(frozen=True, slots=True)
class TypeProjection:
    """Keep unsupported final-type forms as finite consumer diagnostics."""

    value: TypeView | None
    reason: TypeProjectionReason | None = None


@dataclass(frozen=True, slots=True)
class ModelArtifactAddress:
    """Locate actual definitions beneath the caller's explicit model-package anchor."""

    result_key: tuple[str, ...] | Literal["single"]
    relative_path: tuple[str, ...]
    model_package: str
    secondary_definitions: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class ModelFieldFacts:
    """Keep adopted model semantics separate from each original wire occurrence.

    `wire_null` says the field's wire value may be JSON null, by its schema's nullability or its own type, rather
    than by an optional fallback or the model configuration (``_target_binding.py:_Models.wire_null``).
    `annotation_null` says the emitted annotation accepts None at all, whether its type holds None or the field adds
    it (``model/_field_imports.py:field_admits_none``). `explicit_name` says an `--aliases` entry
    of the field's class scope gave its name, which is never renamed. `constructor_required` says the model's
    constructor requires the field, and `in_init` that the field takes part in it, as the model's assignment facts
    tell. `default` is the field's default when it is a JSON boolean, number or string, whatever the backend writes
    of it (a TypedDict writes none).
    """

    required: bool
    nullable: bool | None
    has_default: bool
    read_only: bool
    write_only: bool
    type: TypeView
    backend: BackendFieldFacts
    wire_null: bool
    annotation_null: bool
    explicit_name: bool
    constructor_required: bool
    in_init: bool
    default: LiteralScalar | None = None


@dataclass(frozen=True, slots=True)
class FinalModelSymbol:
    """Identify a real emitted declaration without retaining its generation graph.

    `source` is the path of the schema the declaration is generated from, and `discriminator` the one the schema of a
    union that reuse replaced with an equal union declares. An enum's `value_types` are the JSON types of its values.
    A Pydantic model's or dataclass's `extra` and `by_name` are what the configuration it applies, its bases' as
    Pydantic applies them included, says of extra members and of validation by field name; `extra` is None where a
    configured base class the generator does not read may set it, and for any other declaration. `min_properties`
    is the fewest properties the property-count check a model writes accepts (`--generate-schema-validators`), 0
    where it writes none.
    """

    id: SymbolId
    model: GraphObjectId
    reference: GraphObjectId
    backend: BackendName | None
    kind: Literal["model", "root", "alias", "enum", "custom"]
    name: str
    artifact: ModelArtifactAddress | None
    order: int
    bases: tuple[SymbolId, ...]
    fields: tuple[FieldSlot, ...]
    is_alias: bool
    facts: BackendModelFacts | None
    values: tuple[LiteralScalar | None, ...] = ()
    source: str = ""
    discriminator: UnionDiscriminator | None = None
    value_types: tuple[str, ...] = ()
    extra: Literal["allow", "forbid", "ignore"] | None = None
    by_name: bool = False
    min_properties: int = 0


WRAPPER_KINDS: Final = frozenset({"alias", "root"})
"""The kinds of the symbols that only stand for another type: aliases and root models."""

BindingReason: TypeAlias = Literal[
    "BND_MODEL_SCOPE_REQUIRED",
    "BND_UNRESOLVED_REFERENCE",
    "BND_AMBIGUOUS_REPLACEMENT",
    "BND_TYPE_EXPRESSION_UNSUPPORTED",
    "BND_SYMBOL_NOT_EMITTED",
]


@dataclass(frozen=True, slots=True)
class FieldUseBinding:
    """Join a consumer's wire member to its real declaring slot or explicit exclusion."""

    member_kind: Literal[
        "property",
        "required_only",
        "additional_properties",
        "pattern_properties",
        "root_value",
        "discriminator_synthetic",
    ]
    wire_name: str | None
    consumer: SymbolId
    slot: FieldSlot | None
    model_facts: ModelFieldFacts | None
    schema: SourceLocation | None
    direction: Direction
    exclusion: Literal["read_only", "write_only", "tag"] | None = None


@dataclass(frozen=True, slots=True)
class PartSchema:
    """How the members of a multipart body are sent as parts, by the types the models give them.

    A member holds files when the parser reads its values, or its items', as raw octets (BINARY_CONTENT) and the models
    type them as bytes or as plain `str` (`text` says a type is `str`, whose text is sent as UTF-8). A binary string
    the models give any other type is sent as the part of that type. A member repeats as an item container, one part
    for each item; and its values, or its items', are structured when one of their types is a model, a mapping or an
    item container. `value` is the type the body's direction gives its values, which a part read on its own is read by.
    """

    file: bool
    repeated: bool
    structured: bool
    value: TypeView | None = None
    text: bool = False


@dataclass(frozen=True, slots=True)
class PartFacts:
    """How a multipart body encodes its parts, by the type and members its use binds.

    `object` says its type is one object, a union of objects that agree on the parts of each property, or takes any
    value; `members` gives each property's encoding by wire name, and `extra` that of any other property: none when
    its schema allows no others or the model the parts are read into or written from drops them, None when any value.
    `loose` is that of any other part the schema allows, which a reader that keeps the parts itself takes.
    """

    object: bool
    members: tuple[tuple[str, PartSchema], ...]
    extra: PartSchema | Literal["closed"] | None
    loose: PartSchema | Literal["closed"] | None = None


LeafStep: TypeAlias = Literal["items", "values"]


@dataclass(frozen=True, slots=True)
class KindAt:
    """The lexical kind of a text leaf by the type bound for it, and where the schema of its values is.

    A leaf whose type has no one kind (``_target_types.TypeTables.lexical_kind``) has None, which is refused at
    `source`.
    """

    source: SourceLocation
    kind: LexicalKind | None


@dataclass(frozen=True, slots=True)
class MemberShape:
    """One member of an object written as text: its name, its kind, and whether it repeats.

    A member without a kind is any string. `value` is the shape of a member's values that have no one kind, such as an
    object or a union of a scalar and an object, which only the bracket form writes.
    """

    name: str
    kind: KindAt | None = None
    repeated: bool = False
    value: TextShape | None = None


@dataclass(frozen=True, slots=True)
class TextShape:
    """How a use's values are written as parameter text or as URL-encoded members, by the type its use binds.

    A scalar or an array has the kind of its value or items; an object has the members of the model it holds, then
    any other property's, none when the model allows no others. `problem` is the location and message of why no
    builtin encoding writes the values. `single` marks an array whose values may also be one item alone. For the
    bracket form, `items` is the shape of an array's items that have no one kind, and `choices` the shapes of the
    members of a union laid out unlike each other, such as a scalar and an object, of which a value is one.
    """

    shape: Literal["scalar", "array", "object"]
    kind: KindAt | None = None
    members: tuple[MemberShape, ...] = ()
    additional: MemberShape | None = None
    problem: tuple[SourceLocation, str] | None = None
    single: bool = False
    items: TextShape | None = None
    choices: tuple[TextShape, ...] = ()


@dataclass(frozen=True, slots=True)
class EncodingFacts:
    """How the value of a parameter, a header or a form is written as text, by the type and members its use binds.

    `value` is its shape as one parameter value, `form` as URL-encoded members, and `members` each property's shape
    as one parameter value, by the property's wire name. `extras` is where the schema of a form's other properties
    is, and the type of their values, when the model it holds, or a base of it, types them, or its mapping does.
    `declared` says the class it holds takes them by the configuration it applies, or as its schema's `true` or a
    schema where that configuration does not drop them, where one whose schema leaves them unsaid takes them by
    default.
    """

    value: TextShape
    form: TextShape
    members: tuple[tuple[str, TextShape], ...] = ()
    extras: tuple[SourceLocation, TypeView] | None = None
    declared: bool = False


@dataclass(frozen=True, slots=True)
class TypeUseBinding:
    """Bind one actual source occurrence without inventing an unavailable type.

    `default` is the JSON boolean, number, or string default a parameter's schema declares, `parts` what the
    schema of a multipart body says of its parts, `encoding` how a parameter, header or form schema is written as
    text, and `keywords` the title, description, deprecation, examples and default the schema of a parameter or
    of a request or response body declares. `described` is what a request body's schema says of each property it
    describes, by wire name.
    `argument` spells the type a parameter's argument takes: its type with each alias and root model by the type it
    stands for. `binary` is where the first value the models hold as raw octets sits that the use carries as text:
    in a JSON, text or URL-encoded media, an item schema, a parameter or header, or a multipart part that holds no
    files. `octets` says the models hold every alternative of the whole value of a JSON, text or binary media as raw
    octets, which the media carries as the raw body, and `checked` that the models constrain those bytes, which the
    targets then validate by the model. `text` says the models type a binary media's value as enums or literals of
    strings, which the media carries as text read by the model.
    """

    id: TypeUseId
    state: Literal["bound", "not_generated", "invalid"]
    type: TypeView | None
    reason: BindingReason | None
    members: tuple[FieldUseBinding, ...] = ()
    schema: SourceLocation | None = None
    default: LiteralScalar | None = None
    parts: PartFacts | None = None
    encoding: EncodingFacts | None = None
    keywords: tuple[tuple[str, FrozenLiteral], ...] = ()
    described: tuple[tuple[str, str], ...] = ()
    argument: ModelHint | None = None
    binary: SourceLocation | None = None
    octets: bool = False
    checked: bool = False
    text: bool = False


@dataclass(frozen=True, slots=True)
class SourceReference:
    """Retain a metadata reference and whether it reaches an object of a document that loads."""

    source: SourceLocation
    reference: str
    target: SourceLocation | None
    state: Literal["resolved", "document_not_observed", "pointer_missing", "invalid_pointer", "invalid_target", "cycle"]


WireKind: TypeAlias = Literal[
    "parameter", "request_body", "response", "header", "media", "encoding", "link", "callback", "security_scheme"
]


@dataclass(frozen=True, slots=True)
class WireDeclaration:
    """Freeze non-schema wire facts while retaining original source/schema locations."""

    kind: WireKind
    name: str | None
    declaration: DeclarationId
    use_site: SourceLocation
    facts: tuple[tuple[str, FrozenLiteral], ...]
    schemas: tuple[TypeUseId, ...] = ()
    children: tuple[WireDeclaration, ...] = ()
    references: tuple[SourceReference, ...] = ()


@dataclass(frozen=True, slots=True)
class IgnoredDeclaration:
    """Describe one semantic exclusion at its actual source and original use site."""

    source: SourceLocation
    use_site: SourceLocation
    owner: str
    media: str | None
    wire_name: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class OperationContract:
    """Retain effective ordered wire values independently from parser naming paths."""

    id: OperationId
    declaration: DeclarationId
    method: str
    path: str
    explicit_operation_id: bool
    servers_declared: bool
    order: int
    facts: tuple[tuple[str, FrozenLiteral], ...]
    parameters: tuple[WireDeclaration, ...]
    request_body: WireDeclaration | None
    responses: tuple[WireDeclaration, ...]
    callbacks: tuple[WireDeclaration, ...]
    ignored: tuple[IgnoredDeclaration, ...]

    @property
    def operation_id(self) -> str | None:
        """Return the operationId the operation declares as a nonempty string, or None."""
        if not self.explicit_operation_id:
            return None
        value = scalar_fact(self.facts, "operationId")
        return value if isinstance(value, str) and value else None


@dataclass(frozen=True, slots=True)
class MessageContract:
    """One message of an AsyncAPI channel, which the described application sends or receives.

    `payload` is the location of the schema its payload binds as: the payload's own, or the schema a payload that is
    only a `$ref` names. `codec` is how the message travels, as the payload's models decide: `json` coded by them,
    `utf8` text, `bytes`, or `event`, a server-sent event whose data they decode as JSON.
    """

    declaration: SourceLocation
    action: Literal["send", "receive"]
    codec: MessageCodec
    payload: SourceLocation


@dataclass(frozen=True, slots=True)
class ChannelSkip:
    """Why a client does not open a channel: the client feature it uses (None for none), and a message."""

    feature: str | None
    message: str


@dataclass(frozen=True, slots=True)
class ChannelContract:
    """An AsyncAPI channel, which a client opens through its handshake, a GET operation, as `kind` says.

    A `websocket` channel's handshake upgrades to a WebSocket, and an `sse` channel's answers with a server-sent event
    stream. `name` is the channel's id (AsyncAPI 3) or address (AsyncAPI 2). `handshake` is None where a skip leaves
    no address to open. `subprotocols` are those the handshake offers.
    """

    use_site: SourceLocation
    name: str
    handshake: OperationContract | None
    messages: tuple[MessageContract, ...]
    skips: tuple[ChannelSkip, ...]
    subprotocols: tuple[str, ...] = ()
    kind: Literal["websocket", "sse"] = "websocket"


@dataclass(frozen=True, slots=True)
class OpenAPIVersions:
    """The OpenAPI version the parser reads each loaded document by.

    `root` is the root document's: `--schema-version`, else the version it declares. `documents` gives the others that
    --read-schema-version-per-document reads by a version of their own; without the option it is empty, and every
    document reads as the root.
    """

    root: OpenAPIVersion = OpenAPIVersion.V31
    documents: tuple[tuple[SourceDocumentId, OpenAPIVersion], ...] = ()

    def of(self, location: SourceLocation) -> OpenAPIVersion:
        """Return the version the document of a location is read by."""
        return next((version for document, version in self.documents if document == location.document), self.root)

    def declared(self, declaration: WireDeclaration) -> OpenAPIVersion:
        """Return the version the document that declares a parameter, an encoding or a header is read by."""
        return self.of(declaration.declaration.location)


@dataclass(frozen=True, slots=True)
class GeneratedTypeContractBatch:
    """Own one accepted attempt's immutable contracts, with no parser or source mappings.

    `openapi` is the OpenAPI version the parser reads the root document by: `--schema-version`, else the version it
    declares; `document_versions` those of the documents --read-schema-version-per-document reads by their own
    (`OpenAPIVersions`). `document_facts` are the info, tags and servers the root document declares. `hint_type` is
    the model generator's configured type class, which composes model types as the models spell them, and
    `hint_imports` the names its spellings write as they are. `names` names generated API code with the models'
    naming options. `channels` are the channels of an AsyncAPI input, whose handshakes are its operations, and None
    for an OpenAPI input.
    """

    attempt: AttemptId
    root_selector_document: str
    documents: tuple[SourceDocument, ...]
    operations: tuple[OperationContract, ...]
    type_uses: tuple[TypeUseBinding, ...]
    symbols: tuple[FinalModelSymbol, ...]
    artifacts: tuple[ModelArtifactAddress, ...]
    fields: tuple[FieldUseBinding, ...]
    security_schemes: tuple[WireDeclaration, ...] = ()
    api_scope: bool = False
    openapi: OpenAPIVersion = OpenAPIVersion.V31
    document_versions: tuple[tuple[SourceDocumentId, OpenAPIVersion], ...] = ()
    document_facts: tuple[tuple[str, FrozenLiteral], ...] = ()
    hint_type: type[DataType] | None = None
    hint_imports: tuple[Import, ...] = ()
    names: TargetNames | None = None
    channels: tuple[ChannelContract, ...] | None = None

    @property
    def versions(self) -> OpenAPIVersions:
        """Return the OpenAPI version each loaded document is read by."""
        return OpenAPIVersions(self.openapi, self.document_versions)


ApiKeyLocation: TypeAlias = Literal["query", "header", "cookie"]
Requirement: TypeAlias = tuple[tuple[str, tuple[str, ...]], ...]
RequirementEntry: TypeAlias = tuple[object, tuple[str, ...] | None]

_STATUS_KEY: Final = re.compile(r"[1-5][0-9]{2}")
_SCOPE_TOKEN: Final = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+")
_RANGE_KEY: Final = re.compile(r"([1-5])[xX]{2}")

OAUTH_SCHEMES: Final[dict[object, Literal["oauth2", "openid"]]] = {"oauth2": "oauth2", "openIdConnect": "openid"}
"""The security scheme types of OAuth 2.0, by the kind a target names each: a requirement of one lists scope tokens,
and its credential is a bearer token."""
LOCATIONS: Final[dict[object, ParameterLocation]] = {location: location for location in get_args(ParameterLocation)}
API_KEY_LOCATIONS: Final[dict[object, ApiKeyLocation]] = {location: location for location in get_args(ApiKeyLocation)}


def fact(declaration: WireDeclaration | OperationContract, name: str) -> object:
    """Return one scalar wire fact of a declaration or an operation."""
    return scalar_fact(declaration.facts, name)


def parameter_location(declaration: WireDeclaration) -> ParameterLocation:
    """Return the location a parameter declaration sends its value in, one of the five the API walk accepts."""
    return LOCATIONS[fact(declaration, "in")]


def parameter_place(declaration: WireDeclaration) -> tuple[ParameterLocation, str]:
    """Return where a parameter declaration sends its value: its location and its wire name ("" for none).

    Only a querystring has no name. An operation's parameter plans are keyed by this place as declared;
    ``parameter_key`` gives what identifies the parameter.
    """
    return parameter_location(declaration), declaration.name or ""


def parameter_name_key(key: str) -> tuple[ParameterLocation, str] | None:
    """Return the location and wire name that a `location:name` key of a parameter-name setting selects, or None.

    The key is one of the five locations, a colon, and the wire name, empty for a querystring that has no name.
    """
    location, separator, name = key.partition(":")
    if not separator or (known := LOCATIONS.get(location)) is None:
        return None
    return known, name


def response_key(name: str) -> str | None:
    """Return the key of the response that a key of an operation's `responses` declares, or None when it declares none.

    The key is `default`, a status of three ASCII digits from 100 to 599, or a range `1XX` to `5XX` with either case of
    X, which the key spells in upper case. Any other key, an extension such as `x-note`, an empty key, a status with
    another digit (`0204`, `²00`) or a range of other letters, declares no response.
    """
    if name == "default" or _STATUS_KEY.fullmatch(name):
        return name
    return name.upper() if _RANGE_KEY.fullmatch(name) else None


def exact_status(key: str) -> int | None:
    """Return the status a response key (`response_key`) names itself, or None for a range key or `default`."""
    return int(key) if _STATUS_KEY.fullmatch(key) else None


def range_start(key: str) -> int | None:
    """Return the first status of a range key (`response_key`) such as 2XX, or None for a status or `default`."""
    return int(found[1]) * 100 if (found := _RANGE_KEY.fullmatch(key)) else None


def api_key_place(declaration: WireDeclaration) -> tuple[ApiKeyLocation, str] | None:
    """Return where an apiKey security scheme sends its credential: its location and its name.

    None when the declaration is not an apiKey scheme, or names no location of query, header or cookie or no nonempty
    string name, or a header or cookie name that is no token (RFC 9110 section 5.6.2, RFC 6265 section 4.1.1), which
    no request can send.
    """
    location, name = API_KEY_LOCATIONS.get(fact(declaration, "in")), fact(declaration, "name")
    if fact(declaration, "type") != "apiKey" or location is None or not isinstance(name, str) or not name:
        return None
    return (location, name) if location == "query" or is_token(name) else None


def credential_place(declaration: WireDeclaration) -> tuple[ApiKeyLocation, str] | None:
    """Return where a scheme a client sends places its credential: its location and its name.

    An apiKey scheme places it where it names (`api_key_place`), and an http basic or bearer, an oauth2 or an
    openIdConnect scheme in the Authorization header. None is any other declaration.
    """
    if (place := api_key_place(declaration)) is not None:
        return place
    sent = http_scheme(declaration) in {"basic", "bearer"} or fact(declaration, "type") in OAUTH_SCHEMES
    return ("header", "Authorization") if sent else None


def is_required(declaration: WireDeclaration) -> bool:
    """Return whether a parameter, header, or request body declaration is required: its `required` fact is true.

    The binder records a path parameter that a placeholder of its path names as required.
    """
    return fact(declaration, "required") is True


def operation_literal(operation: OperationContract, name: str) -> FrozenLiteral | None:
    """Return one effective wire fact of an operation as recorded, such as its security or servers."""
    return literal_fact(operation.facts, name)


def requirement_alternatives(value: FrozenLiteral) -> tuple[tuple[RequirementEntry, ...] | None, ...] | None:
    """Return the alternatives of a declared security requirement list in source order, or None when it is not a list.

    An alternative that is not a mapping is None. Each entry of one holds the scheme name its key gives (the key's
    scalar value, None for a key that is not a scalar) and the scopes it lists (None unless a list of strings).
    """
    if not isinstance(value, LiteralSequence):
        return None
    return tuple(
        tuple((key.value if isinstance(key, LiteralScalar) else None, _texts(scopes)) for key, scopes in item.entries)
        if isinstance(item, LiteralMapping)
        else None
        for item in value.items
    )


def _texts(value: FrozenLiteral) -> tuple[str, ...] | None:
    return all_or_none(map(literal_text, value.items)) if isinstance(value, LiteralSequence) else None


def security_requirements(operation: OperationContract) -> tuple[Requirement, ...] | None:
    """Return an operation's security requirement alternatives in source order, each scheme name with its scopes.

    They are empty when the operation declares no security, and None when its security is not a list of mappings from
    string names to lists of string scopes.
    """
    if (value := operation_literal(operation, "security")) is None:
        return ()
    if (alternatives := requirement_alternatives(value)) is None:
        return None
    return all_or_none(
        None if alternative is None else all_or_none(map(_named_scopes, alternative)) for alternative in alternatives
    )


def _named_scopes(entry: RequirementEntry) -> tuple[str, tuple[str, ...]] | None:
    name, scopes = entry
    return (name, scopes) if isinstance(name, str) and scopes is not None else None


def scope_problem(
    name: str, declaration: WireDeclaration, scopes: tuple[str, ...] | None, openapi: OpenAPIVersion
) -> str | None:
    """Return what a requirement gets wrong in the scopes it lists for a scheme, or None when they are valid.

    An oauth2 or openIdConnect scheme lists scope tokens (RFC 6749 section 3.3). Any other scheme lists role names,
    which OpenAPI 3.1 leaves to the API (any text) and OpenAPI 3.0 does not allow (its array must be empty). `scopes` is
    None when the requirement lists them as anything but an array of strings; `openapi` is the version of the document
    that uses the operation, whose schemes the requirement names (`operation_schemes`).
    """
    if scopes is None:
        return f"must list its scopes as an array of strings for scheme {stable_repr(name)}"
    tokens = fact(declaration, "type") in OAUTH_SCHEMES
    if tokens and not all(map(_SCOPE_TOKEN.fullmatch, scopes)):
        return f"requires valid scope tokens for scheme {stable_repr(name)}"
    if scopes and not tokens and openapi == OpenAPIVersion.V30:
        return f"lists scopes for scheme {stable_repr(name)}, whose type takes none in OpenAPI 3.0"
    return None


def scheme_catalogues(batch: GeneratedTypeContractBatch) -> dict[SourceDocumentId, dict[str, WireDeclaration]]:
    """Return the security schemes each loaded document declares, by name, in the order the batch binds them."""
    catalogues: dict[SourceDocumentId, dict[str, WireDeclaration]] = {}
    for declaration in batch.security_schemes:
        catalogues.setdefault(declaration.use_site.document, {})[declaration.name or ""] = declaration
    return catalogues


def operation_schemes(
    catalogues: Mapping[SourceDocumentId, Mapping[str, SchemeT]], operation: OperationContract
) -> Mapping[str, SchemeT]:
    """Return the schemes the security requirements of an operation name: those of the document that uses it."""
    return catalogues.get(operation.id.use_site.document, {})


def http_scheme(declaration: WireDeclaration) -> str | None:
    """Return the scheme an http security scheme names, in lower case, or None when it is not one or names none."""
    scheme = fact(declaration, "scheme")
    return scheme.lower() if fact(declaration, "type") == "http" and isinstance(scheme, str) and scheme else None


def unresolved_reference(declaration: WireDeclaration) -> SourceReference | None:
    """Return the first reference of a declaration that reaches no object or whose document does not load, or None."""
    return next((item for item in declaration.references if item.state != "resolved"), None)


def label(operation: OperationContract) -> str:
    """Return the method and path that name an operation in messages, and the address of a channel's handshake."""
    if operation.id.kind == "channel":
        return f"channel {operation.path}"
    return f"{operation.method.upper()} {operation.path}"


def type_uses(declaration: WireDeclaration) -> tuple[TypeUseId, ...]:
    """Return the type uses of a declaration: its own, then those of its children."""
    return (*declaration.schemas, *(use for child in declaration.children for use in child.schemas))


def children_of(declaration: WireDeclaration, kind: WireKind) -> Iterator[WireDeclaration]:
    """Return the children of a declaration of one kind, in order."""
    return (child for child in declaration.children if child.kind == kind)


def request_media(operation: OperationContract) -> tuple[WireDeclaration, ...]:
    """Return the media of an operation's request body, none without one."""
    return () if operation.request_body is None else operation.request_body.children


def encoding_headers(operation: OperationContract) -> Iterator[WireDeclaration]:
    """Return the headers the encodings of an operation's request body declare, in order."""
    return (
        header
        for media in request_media(operation)
        for encoding in children_of(media, "encoding")
        for header in children_of(encoding, "header")
    )


def uses_by_id(batch: GeneratedTypeContractBatch) -> dict[TypeUseId, TypeUseBinding]:
    return {use.id: use for use in batch.type_uses}


def symbols_by_id(batch: GeneratedTypeContractBatch) -> dict[SymbolId, FinalModelSymbol]:
    """Return a batch's emitted symbols by their identity."""
    return {symbol.id: symbol for symbol in batch.symbols}


def members_by_consumer(batch: GeneratedTypeContractBatch) -> dict[SymbolId, list[FieldUseBinding]]:
    """Return a batch's field bindings by the symbol that has them, each in the order its class declares them."""
    members: dict[SymbolId, list[FieldUseBinding]] = {}
    for member in batch.fields:
        members.setdefault(member.consumer, []).append(member)
    return members


def property_members(members: Iterable[FieldUseBinding]) -> Iterator[tuple[str, SourceLocation, FieldUseBinding]]:
    """Yield each property member of a model, its allOf branches' included, with its wire name and schema."""
    for member in members:
        if member.member_kind == "property" and member.wire_name is not None and member.schema is not None:
            yield member.wire_name, member.schema, member


def wrapped_facts(members: Mapping[SymbolId, Sequence[FieldUseBinding]], symbol: SymbolId) -> ModelFieldFacts | None:
    """Return the facts of the value an alias or root model stands for: those of its one bound member, or None.

    The binder gives such a symbol only the `root_value` member of its one field.
    """
    return next((facts for member in members.get(symbol, ()) if (facts := member.model_facts) is not None), None)


def wrapped_type(members: Mapping[SymbolId, Sequence[FieldUseBinding]], symbol: SymbolId) -> TypeView | None:
    """Return the type an alias or root model stands for, or None when the batch binds none."""
    return None if (facts := wrapped_facts(members, symbol)) is None else facts.type


def schema_uses(uses: Iterable[TypeUseBinding]) -> dict[tuple[SourceDocumentId, str, Direction], TypeUseBinding]:
    """Index the value use of each schema occurrence by its location and the direction whose model it projects."""
    return {
        (use.id.use_site.document, use.id.use_site.pointer, use.id.direction): use
        for use in uses
        if use.id.role == "schema" and use.id.projection == "value"
    }


BackendName: TypeAlias = Literal["dataclass", "pydantic_dataclass", "pydantic", "typeddict", "msgspec"]
DefaultKind: TypeAlias = Literal[
    "absent", "none", "literal", "expression", "factory", "msgspec_unset", "pydantic_missing", "opaque"
]


@dataclass(frozen=True, slots=True)
class EmittedFieldFacts:
    """Observe constructor syntax without claiming arbitrary callable execution results."""

    emitted: bool
    emitted_default_kind: DefaultKind
    emitted_default_value: FrozenLiteral | SourceExpression | None
    qualifiers: tuple[str, ...]
    constructor_keywords: tuple[tuple[str, TypeArgument], ...]


@dataclass(frozen=True, slots=True)
class KnownBackendValue:
    """Retain a finite declaration, including explicit None and False."""

    value: TypeArgument
    state: Literal["known"] = "known"


@dataclass(frozen=True, slots=True)
class OpaqueBackendValue:
    """Keep unavailable semantics distinct from builtin defaults."""

    reason: Literal["custom_origin", "unsupported_value"]
    state: Literal["opaque"] = "opaque"


BackendValue: TypeAlias = KnownBackendValue | OpaqueBackendValue


@dataclass(frozen=True, slots=True)
class BackendFieldFacts:
    """Freeze builtin field declarations separately from their runtime effects."""

    backend: BackendName
    emitted: EmittedFieldFacts


@dataclass(frozen=True, slots=True)
class BackendSetting:
    """Distinguish an omitted declaration from explicit None and unknown presence."""

    name: str
    present: bool | None
    value: BackendValue


@dataclass(frozen=True, slots=True)
class BackendModelFacts:
    """Keep finite adopted model declarations independently of runtime defaults."""

    backend: BackendName
    parameters: tuple[BackendSetting, ...]
    configuration: tuple[BackendSetting, ...]
    functional_typeddict: bool


@dataclass(frozen=True, slots=True)
class ModelArtifact:
    """Retain logical relative paths and bytes from the ordinary emission owner."""

    path: tuple[str, ...]
    content: bytes
    encoding: str = "utf-8"
