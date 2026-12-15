"""Render the Python modules of a client target from its plan."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import starmap
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, Final, Literal, TypeAlias

from datamodel_code_generator._api_generation import RenderedFile, runtime_files
from datamodel_code_generator._client._compiled_templates import arguments as arguments_template
from datamodel_code_generator._client._compiled_templates import client as client_template
from datamodel_code_generator._client._compiled_templates import helper_plans as helper_plans_template
from datamodel_code_generator._client._compiled_templates import helpers as helpers_template
from datamodel_code_generator._client._compiled_templates import mcp_server as mcp_server_template
from datamodel_code_generator._client._compiled_templates import operations as operations_template
from datamodel_code_generator._client._compiled_templates import readme as readme_template
from datamodel_code_generator._client._compiled_templates import resource as resource_template
from datamodel_code_generator._client._compiled_templates import runtime as runtime_template
from datamodel_code_generator._client._compiled_templates import security as security_template
from datamodel_code_generator._client._compiled_templates import tools as tools_template
from datamodel_code_generator._client._compiled_templates import types as types_template
from datamodel_code_generator._client.caching import CacheSpec
from datamodel_code_generator._client.codec_render import render_model_bindings
from datamodel_code_generator._client.docstrings import sections
from datamodel_code_generator._client.facade import Attribute, Lazy, Subclass, facade_module, name_set
from datamodel_code_generator._client.naming import (
    CLIENT_KEYWORDS,
    HELPER_KINDS,
    TYPE_EXPORTS,
    VIEW_KEYWORDS,
    class_prefix,
    header_constant,
    header_decoder,
    helper_classes,
    namespace_class,
    numbered,
    pascal_parts,
    resource_class,
    response_alias,
    twin_name,
)
from datamodel_code_generator._client.plan import member_parts, reachable, success_media, success_response
from datamodel_code_generator._client.polling import STATES, PollingSpec
from datamodel_code_generator._client.protocols import (
    COUNTED_CONTINUATIONS,
    MESSAGE_CODECS,
    POLL_INTERVAL,
    selector_record,
    target_record,
)
from datamodel_code_generator._client.runtime import (
    Capabilities,
    compresses,
    declared_backends,
    declared_helpers,
    declared_security,
)
from datamodel_code_generator._client.sockets import MessageRoute, SocketSpec
from datamodel_code_generator._client.streams import StreamSpec, discriminator, stream_only
from datamodel_code_generator._client.tools import rejected_patterns
from datamodel_code_generator._client.uploads import UploadSpec
from datamodel_code_generator._message_text import english_list, for_count
from datamodel_code_generator._openapi_codec_plan import EXTRAS, codec_module
from datamodel_code_generator._python_syntax import (
    call_text,
    escape_docstring,
    format_docstring,
    from_import,
    keyword_argument,
    set_display,
    subscript_text,
    tuple_display,
)
from datamodel_code_generator._runtime.client.content import CHUNK
from datamodel_code_generator._runtime.client.errors import MAX_ERROR_BODY_BYTES
from datamodel_code_generator._runtime.client.operations import BodyFields, FieldArguments, ServerPlan, ServerVariable
from datamodel_code_generator._runtime.client.options import DEFAULT_RETRY, DEFAULT_TIMEOUT
from datamodel_code_generator._runtime.client.retry import IdempotencyPlan
from datamodel_code_generator._runtime.model_codecs.media import NO_CONTENT, media_kind, media_range
from datamodel_code_generator._runtime.model_codecs.parameters import PATH_SAFE, percent_encoded
from datamodel_code_generator._runtime.protocols import pagination
from datamodel_code_generator._runtime.protocols.caches import CACHED_STATUSES
from datamodel_code_generator._runtime.protocols.options import _KIND_OPTIONS
from datamodel_code_generator._runtime.protocols.pagination import _DEFAULTS as _PAGE_LIMITS
from datamodel_code_generator._runtime.protocols.polling import _DEFAULTS as _POLL_LIMITS
from datamodel_code_generator._runtime.protocols.uploads import _DEFAULTS as _UPLOAD_LIMITS
from datamodel_code_generator._target_contract import NoneType, UnionType
from datamodel_code_generator._target_contract import label as _label
from datamodel_code_generator._target_module import TargetModule
from datamodel_code_generator._target_naming import PATH_PLACEHOLDER, NameScope
from datamodel_code_generator._target_operations import CLIENT, coded_use, operation_docstring, operation_head, tags
from datamodel_code_generator._target_render import (
    Keyword,
    Parameter,
    Plan,
    member_plan,
    parameter_plan,
    record_plan,
    runtime_record,
)
from datamodel_code_generator._target_templates import roles, templated
from datamodel_code_generator._target_types import admits_none, styled_without_none, without_none
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from datamodel_code_generator._client.codec_plan import ClientCodecs, CodecBackend
    from datamodel_code_generator._client.codec_render import RenderedBindings, UseAccessors
    from datamodel_code_generator._client.config import ClientGenerationConfig
    from datamodel_code_generator._client.model_facts import ItemStep
    from datamodel_code_generator._client.naming import Numbered
    from datamodel_code_generator._client.pagination import PaginationSpec
    from datamodel_code_generator._client.plan import (
        ClientPlan,
        FieldBranch,
        HeaderSpec,
        MediaSpec,
        OperationSpec,
        ParameterSpec,
        PartSpec,
        ResourceSpec,
        ResponseSpec,
        ServerSpec,
    )
    from datamodel_code_generator._client.runtime import Helper, RawBody
    from datamodel_code_generator._client.security import CredentialSpec
    from datamodel_code_generator._client.tools import ToolSpec
    from datamodel_code_generator._format_types import PythonVersion
    from datamodel_code_generator._openapi_wire_plan import WirePlan
    from datamodel_code_generator._target_contract import (
        GeneratedTypeContractBatch,
        ModelHint,
        TypeUseBinding,
        TypeUseId,
        TypeView,
    )
    from datamodel_code_generator._target_module import TypeNames
    from datamodel_code_generator._target_templates import Role, Templated, TemplateOverlay

_RUNTIME: Final = "_runtime.client.operations"
_CODECS: Final = "_runtime.client.codecs"
_OPTION_NAMES: Final = ("Clock", "RequestOptions", "RetryOptions", "ServerSelection")
_CLIENTS: Final = (("._async_client", ("AsyncClient", "AsyncClientView")), ("._client", ("Client", "ClientView")))
_KIND_LABELS: Final = {"api_key": "API key", "basic": "HTTP Basic", "bearer": "bearer token"}
_CREDENTIAL_EXAMPLES: Final = {
    "api_key": ("key", "key: str"),
    "basic": ("(username, password)", "username: str, password: str"),
    "bearer": ("token", "token: str"),
}
_CREDENTIAL_VALUES: Final = {"api_key": '"..."', "basic": '("...", "...")', "bearer": '"..."'}
_EXAMPLE_VALUES: Final = {"str": '"..."', "int": "1", "float": "1.0", "bool": "True"}
_FLOW_CLASSES: Final = {
    "client_credentials": ("ClientCredentials", "client credentials"),
    "refresh_token": ("RefreshToken", "refresh token"),
}
_ERROR_NAMES: Final = (
    "APIConnectionError",
    "APIStatusError",
    "APITimeoutError",
    "AuthenticationError",
    "BadRequestError",
    "ConfigurationError",
    "ConflictError",
    "DecodeError",
    "InternalServerError",
    "KnownReasonError",
    "NotFoundError",
    "PermissionDeniedError",
    "RateLimitError",
    "SDKError",
    "UnprocessableEntityError",
)
_AUTH_ERROR_NAMES: Final = ("AuthError", "AuthReason")
_PROTOCOL_ERROR_NAMES: Final = (
    "ProtocolDataError",
    "SessionLimitError",
    "StreamInterruptedError",
    "WebSocketClosedError",
)
_PROTOCOL_ERRORS: Final[dict[Helper, tuple[str, ...]]] = {
    "pagination": ("ProtocolDataError", "SessionLimitError"),
    "polling": ("ProtocolDataError", "SessionLimitError"),
    "streams": ("ProtocolDataError", "SessionLimitError", "StreamInterruptedError"),
    "uploads": ("ProtocolDataError",),
    "cache": ("ProtocolDataError",),
    "websocket": ("ProtocolDataError", "WebSocketClosedError"),
    "webhooks": ("ProtocolDataError",),
}
_PROTOCOL_EXPORTS: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "protocols": {
        "origins": ("Origin",),
        "records": (
            "BodySelector",
            "BodyTarget",
            "HeaderSelector",
            "ParameterTarget",
            "ProgressKey",
            "ProtocolProgress",
            "QuerystringTarget",
            "RequestTarget",
            "Selector",
            "StatusSelector",
        ),
        "references": ("OperationRef",),
    },
    "pagination": {"options": ("PaginationOptions",), "pagination": ("AsyncPager", "Page", "Pager")},
    "polling": {
        "options": ("PollOptions",),
        "records": ("CancelReceipt", "PollSnapshot"),
        "polling": ("AsyncLroHandle", "LroHandle"),
    },
    "streams": {
        "options": ("StreamOptions",),
        "streams": ("AsyncEventStream", "EventStream", "StreamEvent", "UnknownEvent"),
    },
    "uploads": {
        "options": ("UploadOptions",),
        "sources": ("UploadProgress", "UploadSource"),
        "uploads": ("AsyncUploadHandle", "UploadHandle"),
    },
    "cache": {
        "options": ("CacheOptions",),
        "caches": ("AsyncCacheStore", "CacheEntry", "CacheResult", "CacheStore"),
        "cache_stores": ("AsyncMemoryCacheStore", "MemoryCacheStore"),
    },
    "websocket": {
        "options": ("WSOptions",),
        "websocket": ("AsyncWebSocketSession", "Message", "PingReceipt", "WebSocketSession"),
    },
    "webhooks": {
        "references": ("OperationRef",),
        "webhooks": (
            "KeySet",
            "ResolvedWebhookOptions",
            "VerifiedSignature",
            "VerifiedWebhook",
            "Verifier",
            "WebhookOptions",
        ),
    },
}
_LAZY_PROTOCOLS: Final = ("pagination", "polling", "cache_stores", "streams", "uploads", "websocket")
_BODY_NAMES: Final = ("AsyncBinaryBody", "SyncBinaryBody")
_MULTIPART_NAMES: Final = (
    "AsyncBodyInput",
    "AsyncMultipartBody",
    "BodyInput",
    "FieldPart",
    "FilePart",
    "MultipartBody",
)
_RESPONSE_PART_NAMES: Final = ("DecodedPart", "MultipartData")
_PARTS: Final = "_runtime.client.multipart_responses"


class _Facades:
    """Render the facade modules of a client package: its public modules and its package initializers."""

    def __init__(self, capabilities: Capabilities) -> None:
        """Keep the capabilities the package declares."""
        self.capabilities = capabilities

    @staticmethod
    def package() -> Templated:
        """Return the package initializer, which imports a client only when one of its names is first requested."""
        return facade_module(
            "",
            "HTTP client generated by datamodel-code-generator.",
            future=True,
            checking=starmap(from_import, _CLIENTS),
            exports=sorted(name for _, names in _CLIENTS for name in names),
            lazy=tuple(Lazy(name_set(names), ".", module[1:]) for module, names in reversed(_CLIENTS)),
            loader="Import a client on first use, so importing the package loads no HTTP runtime.",
        )

    @staticmethod
    def options() -> Templated:
        """Return the options module: the settings of a client, of its views, of each call, and of retries."""
        return facade_module(
            "options",
            "Settings of each call and of retries: None inherits, and UNSET marks a field whose None removes.",
            future=True,
            imports=(
                from_import("._runtime.client.options", sorted(_OPTION_NAMES)),
                from_import("._runtime.model_codecs.unset", ("UNSET",)),
            ),
            exports=sorted((*_OPTION_NAMES, "UNSET")),
        )

    def errors(self) -> Templated:
        """Return the errors module: the client's errors, its credentials' errors, and those of the declared helpers.

        The helpers' errors load on first use.
        """
        raised = {name for helper in self.capabilities.helpers for name in _PROTOCOL_ERRORS.get(helper, ())}
        protocol = [name for name in _PROTOCOL_ERROR_NAMES if name in raised]
        auth = _AUTH_ERROR_NAMES if self.capabilities.security else ()
        return facade_module(
            "errors",
            "Exceptions of this package's clients: every class derives from SDKError.",
            future=True,
            imports=(
                *((from_import("._runtime.client.auth", auth),) if auth else ()),
                from_import("._runtime.client.errors", _ERROR_NAMES),
            ),
            checking=(from_import("._runtime.protocols.errors", protocol),) if protocol else (),
            exports=sorted((*_ERROR_NAMES, *auth, *protocol)),
            lazy=(Lazy(name_set(protocol), "._runtime.protocols", "errors", cache=True),) if protocol else (),
            loader="Load the protocol helper exceptions only when one of their classes is requested.",
            listing="List the module's names, including the protocol helper exceptions loaded on first use."
            if protocol
            else "",
        )

    @staticmethod
    def responses() -> Templated:
        """Return the responses module: typed results, the metadata of their responses, and raw responses."""
        return facade_module(
            "responses",
            "Typed results of this package's calls, the metadata of their responses, and raw responses.",
            imports=(
                from_import("._runtime.client.raw", ("AsyncRawResponse", "RawResponse")),
                from_import("._runtime.client.responses", ("HeadersView", "Response", "ResponseInfo")),
            ),
            exports=("AsyncRawResponse", "HeadersView", "RawResponse", "Response", "ResponseInfo"),
        )

    @staticmethod
    def types() -> Templated:
        """Return the initializer of the types packages, which exports the type of a JSON value an argument takes."""
        return facade_module(
            "types",
            "The types of the resources, and the type of any JSON value.",
            imports=(from_import(".._runtime.model_codecs.media", sorted(TYPE_EXPORTS)),),
            exports=sorted(TYPE_EXPORTS),
        )

    @staticmethod
    def auth(credentials: tuple[CredentialSpec, ...]) -> Templated | None:
        """Return the auth module: the OAuth providers, and one per flow with a declared token URL, or None."""
        if not any(credential.flows for credential in credentials):
            return None
        classes = tuple(
            Subclass(
                f"{credential.prefix}{base}",
                base,
                f"The {label} provider of the `{credential.name}` credential, at its declared token URL by default.",
                (Attribute("token_url", stable_repr(url), "ClassVar[str | None]"),),
            )
            for credential in credentials
            for flow, url in credential.flows
            if url is not None
            for base, label in (_FLOW_CLASSES[flow],)
        )
        return facade_module(
            "auth",
            "The OAuth token providers of this package's declared flows.",
            imports=(
                *((f"{from_import('typing', ('ClassVar',))}\n",) if classes else ()),
                from_import("._runtime.client.oauth", ("ClientCredentials", "RefreshToken", "TokenSet")),
            ),
            classes=classes,
            exports=sorted({"ClientCredentials", "RefreshToken", "TokenSet", *(item.name for item in classes)}),
        )

    @cached_property
    def body_groups(self) -> tuple[tuple[str, tuple[str, ...]], ...]:
        """Return the names the bodies module imports from each runtime module, none for a module it imports nothing of.

        It exports the binary bodies, the multipart bodies, the parts of multipart responses, and the form data that no
        schema describes, each only when the package's operations declare them.
        """
        capabilities = self.capabilities
        groups = (
            (
                "._runtime.client.bodies",
                _BODY_NAMES if capabilities.binary_bodies or capabilities.multipart_requests else (),
            ),
            ("._runtime.client.multipart", _MULTIPART_NAMES if capabilities.multipart_requests else ()),
            (f".{_PARTS}", _RESPONSE_PART_NAMES if capabilities.multipart_responses else ()),
            ("._runtime.client.operations", ("FormData",) if capabilities.form_data else ()),
        )
        return tuple((module, group) for module, group in groups if group)

    def bodies(self) -> Templated | None:
        """Return the bodies module: the request bodies and media values the package declares, or None without one."""
        if not (groups := self.body_groups):
            return None
        return facade_module(
            "bodies",
            "Request bodies and the values of this package's media types that no schema describes.",
            imports=starmap(from_import, groups),
            exports=sorted(name for _, group in groups for name in group),
        )

    def protocols(self) -> Templated | None:
        """Return the public protocol module: the records, options, and types of the declared helpers, or None.

        The modules of helper sessions, handles, and memory stores load when one of their names is first requested.
        """
        groups: dict[str, set[str]] = {}
        capabilities = self.capabilities
        for helper in (*(("protocols",) if capabilities.protocols else ()), *sorted(capabilities.helpers)):
            for module, names in _PROTOCOL_EXPORTS.get(helper, {}).items():
                groups.setdefault(module, set()).update(names)
        if not groups:
            return None
        lazy = [module for module in _LAZY_PROTOCOLS if module in groups]
        return facade_module(
            "protocols",
            "Public protocol contracts: selectors, helper options, records, resume state, and webhooks.",
            future=True,
            imports=(
                from_import(f".._runtime.protocols.{module}", sorted(groups[module]))
                for module in sorted(groups)
                if module not in lazy
            ),
            checking=(from_import(f".._runtime.protocols.{module}", sorted(groups[module])) for module in sorted(lazy)),
            exports=sorted(name for names in groups.values() for name in names),
            lazy=tuple(Lazy(name_set(sorted(groups[module])), ".._runtime.protocols", module) for module in lazy),
            loader="Load a helper's session, handle, or memory store type when its name is first requested.",
        )

    @staticmethod
    def tools(*, prose: bool, rejected: frozenset[str]) -> Templated:
        """Return the tools module: the tool table of each client, over the plans of every tool.

        A table without `prose` leaves the models' descriptions, titles, and examples out of the JSON schemas it gives,
        and `rejected` holds the patterns of the models that Python's `re` rejects, which an MCP server lists no schema
        of.
        """
        attributes = (
            Attribute("plans", "TOOLS", "ClassVar[tuple[ToolPlan, ...]]"),
            *(() if prose else (Attribute("prose", "False", "ClassVar[bool]"),)),
            *(
                (
                    Attribute(
                        "rejected_patterns", f"frozenset({name_set(sorted(rejected))})", "ClassVar[frozenset[str]]"
                    ),
                )
                if rejected
                else ()
            ),
        )
        return facade_module(
            "tools",
            "Tools over this package's operations, for agents: search them, read their JSON schemas, and call them.",
            future=True,
            imports=(
                f"{from_import('typing', ('ClassVar',))}\n",
                from_import("._async_client", ("AsyncClient",)),
                from_import("._client", ("Client",)),
                from_import("._generated.tools", ("TOOLS",)),
                from_import("._runtime.client.tools", ("AsyncToolTable", "ToolPlan", "ToolTable", "UnknownToolError")),
            ),
            classes=(
                Subclass(
                    "Toolset",
                    "ToolTable[Client]",
                    "The tools of the synchronous client.",
                    attributes,
                ),
                Subclass(
                    "AsyncToolset",
                    "AsyncToolTable[AsyncClient]",
                    "The tools of the asyncio client.",
                    attributes,
                ),
            ),
            exports=("AsyncToolset", "Toolset", "UnknownToolError"),
        )

    @staticmethod
    def mcp_server(package: str) -> Templated:
        """Return the MCP server module: a server over the asyncio client's tool table, served over stdio by `main`."""
        return templated(
            "mcp_server.jinja2",
            mcp_server_template.render_with_scope,
            docstring=f"An MCP server over this package's tools, for agents: `python -m {package}.mcp_server` runs it.",
            imports="\n".join((
                from_import("collections.abc", ("Callable", "Sequence")),
                "",
                from_import("mcp.server", ("Server",)),
                "",
                from_import("._async_client", ("AsyncClient",)),
                from_import("._runtime.client.tool_server", ("command_line", "serve_stdio", "tool_server")),
                from_import(".tools", ("AsyncToolset",)),
            )),
            name=stable_repr(package),
            prog=stable_repr(f"python -m {package}.mcp_server"),
        )

    @staticmethod
    def resource_package(resource: ResourceSpec) -> Templated:
        """Return the initializer of one resource's package, which exports its sync and asyncio classes."""
        sync = sorted(_resource_classes(resource, ""))
        names = sorted(_resource_classes(resource, class_prefix(asynchronous=True)))
        return facade_module(
            f"resources.{resource.namespace}",
            f"The {resource.namespace} resource.",
            imports=(from_import("._async", names), from_import("._sync", sync)),
            exports=sorted((*names, *sync)),
        )

    @staticmethod
    def types_package(resource: ResourceSpec) -> Templated:
        """Return the initializer of one resource's types package, which exports its operations' types."""
        names = sorted(name for spec in resource.operations for name in exports(spec))
        return facade_module(
            f"types.{resource.namespace}",
            f"The types of the {resource.namespace} operations.",
            imports=(from_import("._operations", names),) if names else (),
            exports=names,
        )


@dataclass(frozen=True, slots=True)
class _Model:
    """A payload of a model type: its type, or the spelling of the type an argument of it takes."""

    type: TypeView | ModelHint


@dataclass(frozen=True, slots=True)
class _Parts:
    """A payload of a form-data response with file parts: the value types of its parts, in member order."""

    values: tuple[_Key, ...]


_Key: TypeAlias = _Model | _Parts | str
_PAIR: Final = 2


def _nullable(key: _Key) -> UnionType | None:
    """Return the type of a payload of a model type that is a union with None, or None."""
    return (
        value if isinstance(key, _Model) and isinstance(value := key.type, UnionType) and admits_none(value) else None
    )


_SURFACES: Final = {
    "form": ("bodies", "FormData", ()),
    "multipart": ("bodies", "MultipartData", ("bytes",)),
    "wire": ("types", "JSONValue", ()),
}
_Headers: TypeAlias = "dict[str, tuple[str, list[tuple[ResponseSpec, HeaderSpec]]]]"


Default: TypeAlias = Literal["required", "unset", "none", "value"]


@dataclass(frozen=True, slots=True)
class _Argument:
    """One keyword argument of an operation method: its name, its type spelled in one module, and its default.

    A `value` default is the literal `value` spells.
    """

    name: str
    annotation: str
    default: Default = "required"
    value: str = "None"

    def record(self, module: TargetModule) -> Parameter:
        """Return the argument as a keyword parameter of a signature, with its default expression."""
        match self.default:
            case "required":
                return Parameter(self.name, self.annotation)
            case "unset":
                return Parameter(self.name, self.annotation, module.local("options", "UNSET"))
            case _:
                pass
        return Parameter(self.name, self.annotation, self.value)

    def key(self, module: TargetModule) -> Parameter:
        """Return the argument as a key of a TypedDict, which a call may omit unless the argument is required."""
        if self.default == "required":
            return Parameter(self.name, self.annotation)
        return Parameter(self.name, subscript_text(module.name("typing_extensions", "NotRequired"), (self.annotation,)))

    def lookup(self, module: TargetModule) -> str:
        """Return the argument read from the keywords an unpacked method was given, with its default when omitted."""
        match self.default:
            case "required":
                return f"kwargs[{stable_repr(self.name)}]"
            case "unset":
                return f"kwargs.get({stable_repr(self.name)}, {module.local('options', 'UNSET')})"
            case "value":
                return f"kwargs.get({stable_repr(self.name)}, {self.value})"
            case _:
                pass
        return f"kwargs.get({stable_repr(self.name)})"


@dataclass(frozen=True, slots=True)
class _Variant:
    """One signature's keyword arguments and, for response media choices, its result type."""

    parameters: tuple[_Argument, ...]
    returns: str = ""


_Choice: TypeAlias = "tuple[tuple[_Argument, ...], tuple[_Key, ...]]"
_Branch: TypeAlias = tuple[int, bool, "View", int]
_IMPLEMENTATION: Final = -1


@dataclass(frozen=True, slots=True)
class Signature:
    """One signature of an operation method: its keyword parameters, or the TypedDict it unpacks, and its result."""

    parameters: tuple[Parameter, ...]
    unpacked: str
    returns: str


@dataclass(frozen=True, slots=True)
class Call:
    """An operation method's call of the client core: the operation's plan, its parameters' values, and keywords."""

    operation: str
    parameters: str
    arguments: tuple[Keyword, ...]


@dataclass(frozen=True, slots=True)
class Method:
    """One operation method of a view: its overloads by body and response media, then its implementation.

    `check` names the keywords record an unpacked method checks its keywords with, and is empty otherwise.
    """

    name: str
    view: View
    coroutine: bool
    docstring: str
    overloads: tuple[Signature, ...]
    implementation: Signature
    check: str
    call: Call


@dataclass(frozen=True, slots=True)
class CredentialLabel:
    """A credential argument the runtime reference lists: its name and its scheme kind's label."""

    name: str
    label: str


@dataclass(frozen=True, slots=True)
class CredentialExample:
    """The runtime reference's example of passing the first credential: its name, its value, and the parameters."""

    name: str
    value: str
    annotation: str


def _limit_text(value: float | None, unit: str = "") -> str:
    """Write a helper limit's default as a runtime reference states it: None as no limit, else its number and unit."""
    return "None (no limit)" if value is None else f"{format(value, 'g')}{unit}"


_HELPER_LIMITS: Final = {
    "pagination": {
        "max_pages": _limit_text(_PAGE_LIMITS.max_pages),
        "max_items": _limit_text(_PAGE_LIMITS.max_items),
        "total_timeout": _limit_text(_PAGE_LIMITS.total_timeout, " seconds"),
    },
    "polling": {
        "max_polls": _limit_text(_POLL_LIMITS.max_polls),
        "interval": _limit_text(POLL_INTERVAL, f" {for_count(POLL_INTERVAL, 'second')}"),
        "max_wait": _limit_text(_POLL_LIMITS.max_wait, " seconds"),
        "total_timeout": _limit_text(_POLL_LIMITS.total_timeout, " seconds"),
    },
    "uploads": {
        "chunk_bytes": _limit_text(_UPLOAD_LIMITS.chunk_bytes / 2**20, " MiB"),
        "total_timeout": _limit_text(_UPLOAD_LIMITS.total_timeout, " seconds"),
    },
}
"""The limit defaults of the pagination, polling, and upload helpers, as the runtime reference states them."""


@dataclass(frozen=True, slots=True)
class RuntimePagination:
    """The pagination helper kinds a runtime reference describes: cursors, counted positions, and followed URLs."""

    cursors: bool
    counts: bool
    follows: bool


@dataclass(frozen=True, slots=True)
class RuntimeStreams:
    """The stream helpers a runtime reference describes: their label, and whether NDJSON or resumable ones exist.

    `no_content` tells whether an operation a helper opens or reopens declares a 204 without a body.
    """

    label: str
    ndjson: bool
    resumed: bool
    no_content: bool


_RETRY_STATUSES: Final = tuple(map(str, sorted(DEFAULT_RETRY.statuses)))
_RUNTIME_DEFAULTS: Final = {
    **{name: format(getattr(DEFAULT_TIMEOUT, name), "g") for name in ("connect", "read", "write", "pool")},
    **{name: format(getattr(DEFAULT_RETRY, name), "g") for name in ("initial_delay", "max_delay", "max_retry_after")},
    **{
        name: str(getattr(DEFAULT_RETRY, name))
        for name in ("max_retries", "jitter", "respect_retry_after", "retry_on_pool_timeout")
    },
    "statuses": ", ".join(_RETRY_STATUSES),
    "error_prefix": str(MAX_ERROR_BODY_BYTES // 1024),
    "read_size": str(CHUNK // 1024),
}
"""The runtime defaults a runtime reference states, as it writes them: seconds without a zero fraction, sizes in KiB."""


@dataclass(frozen=True, slots=True)
class Constant:
    """A module-level constant: its name, its annotation, and its value expression."""

    name: str
    annotation: str
    value: str


@dataclass(frozen=True, slots=True)
class HeaderOverload:
    """One overload of a header accessor: the literal type of the header name it takes, and its result type."""

    name: str
    returns: str


@dataclass(frozen=True, slots=True)
class Headers:
    """An operation's response header decoders and their accessor function, one overload per header name.

    `name` is the type of the header name the implementation takes.
    """

    constant: str
    annotation: str
    decoders: str
    operation_id: str
    statuses: str
    entries: str
    function: str
    info: str
    overloads: tuple[HeaderOverload, ...]
    name: str
    returns: str
    docstring: str


@dataclass(frozen=True, slots=True)
class Alias:
    """An operation's response alias in its resource's types module, with its header accessor if it has one."""

    name: str
    value: str
    headers: Headers | None


@dataclass(frozen=True, slots=True)
class Record:
    """A TypedDict of the keyword arguments of one signature: its name, base, docstring, and keys."""

    name: str
    base: str
    docstring: str
    members: tuple[Parameter, ...]


@dataclass(frozen=True, slots=True)
class Credential:
    """A credential argument of a root client: its name, its type, and its scheme's name as a literal."""

    name: str
    annotation: str
    scheme: str


@dataclass(frozen=True, slots=True)
class LazyImport:
    """A name a root client imports only for type checking, and from where."""

    module: str
    name: str


@dataclass(frozen=True, slots=True)
class ClientResource:
    """A root resource attribute of a client: its attribute name, namespace, class, and the module it loads from."""

    name: str
    namespace: str
    class_name: str
    module: str


@dataclass(frozen=True, slots=True)
class ClientChannel:
    """A client's attribute that opens an AsyncAPI channel: its name, the class of its helper, and docstring."""

    name: str
    class_name: str
    docstring: str


@dataclass(frozen=True, slots=True)
class Member:
    """A cached attribute of a resource view: another view of its operations, or a child resource."""

    name: str
    type: str
    docstring: str


@dataclass(frozen=True, slots=True)
class ResourceView:
    """One class of a resource module: the resource or one of its views, with its attributes and methods."""

    name: str
    docstring: str
    attributes: tuple[Member, ...]
    methods: tuple[Method, ...]


@dataclass(frozen=True, slots=True)
class Function:
    """A generated function or method that returns a call of the runtime, awaited when it is a coroutine.

    `positional` are its parameters before `*` and `keywords` those after it; `arguments` are the call's.
    """

    name: str
    positional: tuple[Parameter, ...]
    keywords: tuple[Parameter, ...]
    returns: str
    docstring: str
    function: str
    arguments: tuple[Keyword, ...]
    coroutine: bool = False


@dataclass(frozen=True, slots=True)
class Check:
    """A step of a typed accessor that ends its read: the local keeping the value, its read, and what ends it.

    `none` ends the read at None, `unset`, msgspec's UnsetType when it is not empty, at an unset value, and `missing`,
    Pydantic's MISSING when it is not empty, at a field that holds it.
    """

    value: str
    read: str
    none: bool
    unset: str
    missing: str = ""


@dataclass(frozen=True, slots=True)
class Accessor:
    """A typed accessor of a helper plan: its name, its data and result types, its steps that end it, and its result."""

    name: str
    data: str
    returns: str
    docstring: str
    checks: tuple[Check, ...]
    result: str


@dataclass(frozen=True, slots=True)
class Child:
    """A cached attribute of a helper namespace: its name, the class of its namespace or helper, and its docstring."""

    attribute: str
    class_name: str
    docstring: str


@dataclass(frozen=True, slots=True)
class Namespace:
    """A class of the helper namespaces: its name, docstring, the client core it takes, and its children.

    `wrap` is the protocol core that the root namespace wraps the client's core in, and empty for the other ones.
    """

    name: str
    docstring: str
    core: str
    wrap: str
    children: tuple[Child, ...]


@dataclass(frozen=True, slots=True)
class Handle:
    """A polling helper's own handle class: its name, base, docstring, cancel receipt type, and its cancel plan."""

    name: str
    base: str
    docstring: str
    receipt: str
    plan: str


@dataclass(frozen=True, slots=True)
class HelperClass:
    """The class of one protocol helper: its name, docstring, methods, and a polling helper's own handle class."""

    name: str
    docstring: str
    methods: tuple[Function, ...]
    handle: Handle | None


@dataclass(frozen=True, slots=True)
class _CallShape:
    """What the protocol helper methods of an operation take and pass on: its parameters, body, and option keywords.

    A call passes the parameters as one tuple of their `names`, then the body and the options by keyword; `arguments`
    are the parameters and the body, `signature` their keywords and the options, and `route` the operation's.
    """

    names: tuple[str, ...]
    arguments: tuple[_Argument, ...]
    body: tuple[_Argument, ...]
    options: tuple[Parameter, ...]
    signature: tuple[Parameter, ...]
    route: str

    def function(  # noqa: PLR0917
        self,
        plan: str,
        name: str,
        positional: tuple[Parameter, ...],
        returns: str,
        docstring: str,
        function: str,
        *,
        sent: bool = True,
        extra: tuple[tuple[str, str], ...] = (),
        coroutine: bool = False,
    ) -> Function:
        """Return a helper method calling a runtime function with the core, the plan, and its positional parameters.

        The call then passes the parameters and the body, `extra`, and the options; without `sent` the method takes
        and passes only the options.
        """
        given = (("", tuple_display(self.names)), *((item.name, item.name) for item in self.body)) if sent else ()
        passed = (
            ("", "self._core"),
            ("", plan),
            *(("", item.name) for item in positional),
            *given,
            *extra,
            *((item.name, item.name) for item in self.options),
        )
        keywords = self.signature if sent else self.options
        return Function(name, positional, keywords, returns, docstring, function, _arguments(passed), coroutine)


def _merged(module: TargetModule, types: Iterable[TypeView]) -> str:
    """Return the union of model types as type checkers read them, each member once in the order first seen."""
    return module.union(
        *(
            module.hint(member)
            for value in types
            for member in (value.members if isinstance(value, UnionType) else (value,))
        )
    )


def _literal(literal: str, values: Iterable[str]) -> str:
    return subscript_text(literal, map(stable_repr, values))


def _call(head: str, entries: Iterable[tuple[str, str]]) -> str:
    """Return the call of ``head`` passing the value of each entry by its keyword, empty for a positional one."""
    return call_text(head, (keyword_argument(keyword, value) if keyword else value for keyword, value in entries))


def _arguments(entries: Iterable[tuple[str, str]]) -> tuple[Keyword, ...]:
    """Return the arguments of a call by their keywords, empty for positional ones."""
    return tuple(starmap(Keyword, entries))


def _wire(value: object) -> object:
    """Keep helper literals as ordinary JSON arrays and objects."""
    if isinstance(value, list):
        return list(map(_wire, value))
    return {key: _wire(item) for key, item in value.items()} if isinstance(value, dict) else value


def _mode(*, asynchronous: bool) -> str:
    return "async" if asynchronous else "sync"


def _mode_word(*, asynchronous: bool) -> str:
    """Return the word documentation calls the sync or asyncio side of a package by."""
    return "asyncio" if asynchronous else "synchronous"


def _handle(spec: PollingSpec, prefix: str, python_version: PythonVersion) -> str:
    """Return the name of a polling helper's own handle class, after its dotted name's PascalCase parts."""
    return f"{prefix}{pascal_parts(spec.helper.name.split('.'), python_version)}Handle"


def _route(operation: OperationSpec) -> str:
    """Return the method and path that a helper's docstrings cite, escaped for their literals."""
    return escape_docstring(_label(operation.contract)) or ""


def _sent_path(path: str) -> str:
    """Return a path template as calls send it: literal text RFC 3986 does not allow in a path percent-encoded.

    Placeholders and the percent-encoded octets the document writes stay as they are, and a `%` that starts none is
    encoded, so the literal text reaches the server as path arguments do.
    """
    return "".join(
        f"{{{piece}}}" if index % 2 else percent_encoded(piece, PATH_SAFE)
        for index, piece in enumerate(PATH_PLACEHOLDER.split(path))
    )


def _no_content(operation: OperationSpec) -> bool:
    """Return whether a 204 selects a response of an operation without a body, which ends a stream with no events.

    A 204 selects its own declaration, else its range's, else the default one, as a call's response does.
    """
    return (selected := success_response(operation, NO_CONTENT)) is not None and (
        selected.bodyless or not selected.media
    )


def _pages(helpers: Iterable[PaginationSpec | PollingSpec | CacheSpec | UploadSpec]) -> list[PaginationSpec]:
    return [spec for spec in helpers if not isinstance(spec, PollingSpec | CacheSpec | UploadSpec)]


def _follows(helpers: Iterable[PaginationSpec | PollingSpec | CacheSpec | UploadSpec]) -> bool:
    """Return whether a pagination helper among a package's helpers follows the URLs a server gives."""
    return any(spec.follows for spec in _pages(helpers))


def _caches(helpers: Iterable[PaginationSpec | PollingSpec | CacheSpec | UploadSpec]) -> bool:
    return any(isinstance(spec, CacheSpec) for spec in helpers)


def _named(spec: OperationSpec, key: str) -> dict[str, str]:
    """Return how a README names an operation, by its resource and method name under `key`, and its route.

    The handshake of an AsyncAPI channel, which has no method of its own, is named by its channel's reference.
    """
    name = spec.contract.id.use_site.pointer if spec.contract.id.kind == "channel" else f"{spec.resource}.{spec.name}"
    return {key: name, "method": spec.contract.method.upper(), "path": spec.contract.path}


def _operation_summary(spec: OperationSpec) -> dict[str, object]:
    """Return how a README lists one operation: its route, body arguments, and the fields or reason of each media."""
    reasons = dict(spec.body_only)
    fields = {branch.media_type: branch.fields for branch in spec.fields}
    return {
        **_named(spec, "name"),
        "reference": spec.contract.id.use_site.pointer,
        "body_arguments": spec.body_arguments,
        "media": [
            {
                "media_type": media.media_type,
                "fields": [
                    {"name": field.python_name, "required": field.required}
                    for field in fields.get(media.media_type, ())
                ],
                "reason": reasons.get(media.media_type),
            }
            for media in (() if spec.body is None else spec.body.media)
        ],
    }


def _stub(name: str, parameters: Iterable[Parameter], returns: str) -> str:
    """Return a method's signature as a stub without `self`, one keyword parameter on each line."""
    lines = (
        f"    {item.name}: {item.annotation}{f' = {item.default}' if item.default else ''}," for item in parameters
    )
    return "\n".join((f"def {name}(", "    *,", *lines, f") -> {returns}: ..."))


def _opened(name: str, keywords: Iterable[str], *, stream: bool, channel: bool = False) -> tuple[list[str], list[str]]:
    """Return the statements that open a WebSocket or stream helper and read what it receives, without and with await.

    A WebSocket helper's `connect` is entered with `with` or `async with`, and a stream helper's `open` returns the
    stream, which an asynchronous helper awaits before the block enters it. The helper of an AsyncAPI `channel` is an
    attribute of the client itself.
    """
    owner = "client" if channel else "client.protocols"
    target = call_text(f"{owner}.{name}.{'open' if stream else 'connect'}", keywords)
    value, item = ("stream", "event") if stream else ("session", "message")
    loop, read = f"for {item} in {value}:", f"        print({item}.data)"
    return (
        [f"with {target} as {value}:", f"    {loop}", read],
        [f"async with {'await ' if stream else ''}{target} as {value}:", f"    async {loop}", read],
    )


def _example(argument: _Argument, spec: OperationSpec) -> str:
    """Return the value a README's call gives a required keyword: a literal of its type or media, or `...`."""
    if argument.name == "media_type" and spec.body is not None:
        concrete = next((media.media_type for media in spec.body.media if not media_range(media.media_type)), None)
        return "..." if concrete is None else stable_repr(concrete)
    return _EXAMPLE_VALUES.get(argument.annotation, "...")


def _contract(spec: OperationSpec) -> dict[str, object]:
    """Return the runtime metadata a README declares for one operation."""
    return {
        **_named(spec, "operation"),
        "retry_safety": spec.retry_safety,
        "idempotency": None if (item := spec.idempotency) is None else {"header_name": item.header_name},
        "retry_after_ms_header": spec.retry_after_ms_header,
        "should_retry_header": spec.should_retry_header,
        "security": None
        if spec.security is None
        else [
            {item.scheme.name: list(item.required_scopes) for item in alternative}
            for alternative in spec.security.alternatives
        ],
        "auth_challenge_less_401": spec.auth_challenge_less_401,
    }


def _helper(spec: PaginationSpec | PollingSpec | CacheSpec | UploadSpec | StreamSpec | SocketSpec) -> dict[str, str]:
    """Return how a README lists one protocol helper: its name, kind, and operation."""
    return {"helper": spec.helper.name, "kind": spec.helper.kind, **_named(spec.operation, "operation")}


def exports(spec: OperationSpec) -> tuple[str, ...]:
    """Return the public names the types module of a resource defines for one operation."""
    headers = (header_decoder(spec.name),) if any(response.headers for response in spec.responses) else ()
    return (response_alias(spec.pascal), *headers)


def _response_type(module: TargetModule, spec: OperationSpec) -> str:
    """Return an operation's response alias as a module spells it, imported from its resource's types package.

    The handshake of an AsyncAPI channel has no resource. A WebSocket's declares no response, so its result is None,
    and the GET of a server-sent event channel answers with the event stream, a text response: its result is str.
    """
    if spec.contract.id.kind == "channel":
        return "str" if spec.responses else "None"
    return module.local(f"types.{spec.resource}", response_alias(spec.pascal))


def _result_type(module: TargetModule, operation: OperationSpec | None, value: TypeView | None = None) -> str:
    """Return the type of a helper's result: its result operation's response, else its inline value's, or None."""
    if operation is not None:
        return _response_type(module, operation)
    return "None" if value is None else module.hint(value)


def _operation_plan(module: TargetModule, index: int) -> str:
    """Return the registry plan of an operation as a module spells it, imported from the registry module itself."""
    return module.local("_operations", numbered("OPERATION", index))


def _binary_body(module: TargetModule, prefix: str) -> str:
    """Return the class of the binary bodies the sync (empty `prefix`) or asyncio (`Async`) client sends."""
    return module.local("bodies", f"{prefix or 'Sync'}BinaryBody")


def _header_names(spec: OperationSpec) -> _Headers:
    """Return each declared header name, case-folded, with its spelling and the responses that declare it."""
    names: _Headers = {}
    for response in spec.responses:
        for header in response.headers:
            names.setdefault(header.name.lower(), (header.name, []))[1].append((response, header))
    return names


View: TypeAlias = Literal["plain", "metadata", "raw", "streaming"]
_SIGNATURE_VIEWS: Final[tuple[View, ...]] = ("plain", "metadata", "raw", "streaming")
_VIEWS: Final[tuple[tuple[View, str, str, str], ...]] = (
    ("metadata", "with_response", "WithResponse", "returning each result with its response metadata"),
    ("raw", "with_raw_response", "WithRawResponse", "returning each raw response with its body read into memory"),
    (
        "streaming",
        "with_streaming_response",
        "WithStreamingResponse",
        "returning blocks that send each call on entry and stream its response",
    ),
)


def _resource_classes(resource: ResourceSpec, prefix: str) -> tuple[str, ...]:
    """Return the classes a resource module defines: the resource's, then each view's."""
    return (
        resource_class(resource.pascal, prefix),
        *(resource_class(resource.pascal, prefix, suffix) for _, _, suffix, _ in _VIEWS),
    )


def _core_call(
    module: TargetModule, spec: OperationSpec, *, media: bool, values: Mapping[str, str] | None = None
) -> Call:
    """Return the call an operation method makes of the client core: its parameters, or the values read for them.

    It passes the response media type only when its signature takes one.
    """

    def value(name: str) -> str:
        return name if values is None else values[name]

    arguments: list[Keyword] = []
    if spec.body is not None:
        arguments.append(Keyword("body", value("body")))
        if names := spec.field_names:
            arguments.append(Keyword("fields", tuple_display(value(name) for name in names)))
        arguments.append(Keyword("media_type", value("media_type")))
    arguments.append(Keyword("options", value("options")))
    if media:
        arguments.append(Keyword("response_media_type", value("response_media_type")))
    return Call(
        _operation_plan(module, spec.index),
        tuple_display(value(parameter.python_name) for parameter in spec.parameters),
        tuple(arguments),
    )


class _Typing:
    """Spell the payload types of a planned client: model types, or schema-less surfaces."""

    def __init__(
        self,
        plan: ClientPlan,
        accessors: dict[TypeUseId, UseAccessors],
        *,
        types: TypeNames,
    ) -> None:
        """Keep the plan, the model type names, and the codec accessors of every bound use."""
        self.plan = plan
        self.types = types
        self.accessors = accessors

    @staticmethod
    def key(kind: str, use: TypeUseBinding | None) -> _Key:
        """Return the identity of one payload type: its model type, or a schema-less surface."""
        if kind == "binary":
            return "bytes"
        if use is None or use.type is None:
            return {"text": "str", "form": "form", "multipart": "multipart"}.get(kind, "wire")
        return _Model(use.type)

    @staticmethod
    def spell(module: TargetModule, key: _Key) -> str:
        """Return the spelling of one payload type in a module."""
        match key:
            case _Model():
                return module.hint(key.type)
            case _Parts():
                return subscript_text(module.local("bodies", "MultipartData"), (_Typing.values(module, key),))
            case str() if (surface := _SURFACES.get(key)) is not None:
                package, name, arguments = surface
                head = module.local(package, name)
                return subscript_text(head, arguments) if arguments else head
            case _:
                pass
        return key

    @staticmethod
    def values(module: TargetModule, key: _Parts) -> str:
        """Return the union of the value types of a response's parts."""
        return _Typing.union(module, key.values, "")

    def argument(self, module: TargetModule, parameter: ParameterSpec) -> str:
        """Return the type of one parameter's keyword argument, with UNSET when it is optional without a default.

        A model type is spelled as the type its argument takes, through its aliases and root models, and without None
        for a required parameter written by its style (`styled_without_none`).
        """
        kind = media_kind(parameter.plan.content_media_type) if parameter.plan.content_media_type else "json"
        use = parameter.use
        key = self.key("json" if kind == "form" else kind, use)
        if (
            parameter.argument is not None
            and (written := styled_without_none(parameter.argument, parameter.plan)) is not None
        ):
            key = _Model(written)
        elif isinstance(key, _Model) and use is not None and use.argument is not None:
            key = _Model(use.argument)
        surface = self.spell(module, key)
        if parameter.required or parameter.default is not None:
            return surface
        return module.union(surface, module.local("options", "UNSET"))

    def surface(self, module: TargetModule, kind: str, use: TypeUseBinding | None) -> str:
        """Return the payload type of one media or parameter: its model type, or schema-less surface."""
        return self.spell(module, self.key(kind, use))

    def payloads(self, response: ResponseSpec, media_type: str | None = None) -> list[_Key]:
        """Return the value types one response yields, restricted to those a media type or range dispatches to."""
        if response.bodyless or not response.media:
            return ["None"]
        chosen = (
            None if media_type is None else reachable(media_type, tuple(item.media_type for item in response.media))
        )
        return [
            self.key(media.kind, media.use) if media.members is None else self.parts(media)
            for media in response.media
            if chosen is None or media.media_type in chosen
        ]

    def parts(self, media: MediaSpec) -> _Parts:
        """Return the payload of a response read as parts: each part's type, bytes for files and untyped extras."""
        return _Parts(
            tuple(
                dict.fromkeys(
                    "bytes" if part.use is None else self.key("json", part.use) for part in member_parts(media)
                )
            )
        )

    def successes(self, spec: OperationSpec, media_type: str | None = None) -> tuple[_Key, ...]:
        """Return every success value type without repeats, restricted to one media type when given."""
        keys = (key for response in spec.responses if response.success for key in self.payloads(response, media_type))
        return tuple(dict.fromkeys(keys))

    @staticmethod
    def union(module: TargetModule, keys: Iterable[_Key], empty: str) -> str:
        """Return the union of payload types in a module, or the spelling of an empty union.

        A union of several types holds the None of each once, last, as the model generator writes a union with None.
        """
        found = tuple(keys)
        if len(found) < _PAIR or not any(map(_nullable, found)):
            return module.union(*(_Typing.spell(module, key) for key in found)) or empty
        present = (key if (value := _nullable(key)) is None else _Model(without_none(value)) for key in found)
        return module.union(*(_Typing.spell(module, key) for key in present), module.hint(NoneType()))

    def body_surface(self, module: TargetModule, media: MediaSpec, *, asynchronous: bool) -> str:
        """Return the body type of one request media type in the sync or asyncio client."""
        prefix = class_prefix(asynchronous=asynchronous)
        match media.kind, media.use:
            case "binary", _:
                return _binary_body(module, prefix)
            case "multipart", None:
                values = "str"
            case "multipart", _ if media.members is not None:
                values = self.part_values(module, media)
            case _:
                return self.surface(module, media.kind, media.use)
        return subscript_text(module.local("bodies", f"{prefix}MultipartBody"), (values,))

    def part_values(self, module: TargetModule, media: MediaSpec) -> str:
        """Return the values the field parts of a body sent as parts take: each member's, JSONValue for any extra."""
        keys = (self.key("json", part.use) for part in member_parts(media) if not part.file)
        return self.union(module, keys, "") or module.name("typing_extensions", "Never")

    def codec(self, module: TargetModule, use: TypeUseBinding) -> str:
        """Return the model bindings codec of a use."""
        return self.accessors[use.id].reference(module)


_BINDERS: Final[dict[str, tuple[str, str]]] = {
    "binary": ("_runtime.client.body_sources", "BINARY_BODIES"),
    "multipart": ("_runtime.client.multipart", "MULTIPART_BODIES"),
}


class _Resources(_Typing):
    """Render the root clients and the resource modules with their typed operation methods."""

    def __init__(
        self,
        plan: ClientPlan,
        accessors: dict[TypeUseId, UseAccessors],
        *,
        unpacked: bool = False,
        helpers: tuple[PaginationSpec | PollingSpec | CacheSpec | UploadSpec, ...] = (),
        streams: tuple[StreamSpec, ...] = (),
        sockets: tuple[SocketSpec, ...] = (),
        channels: tuple[ClientChannel, ...] = (),
        types: TypeNames,
        raw_body: RawBody = "multipart",
        use_schema_description: bool = False,
        use_single_line_docstring: bool = False,
        describe_arguments: bool = False,
    ) -> None:
        """Keep the typing context, unpacked methods' TypedDicts, protocol helpers, and the bodies raw calls take.

        `channels` are the client's attributes of the WebSocket and SSE helpers of AsyncAPI channels, their classes
        unprefixed.

        An operation method's docstring is its configured description, else, with `use_schema_description`, the
        operation's summary and description, else its route, formatted as the models' docstrings are;
        `describe_arguments` adds the sections of `--client-describe-arguments` after it.
        """
        super().__init__(plan, accessors, types=types)
        self.records = _Records(self) if unpacked else None
        self.helpers = helpers
        self.streams = streams
        self.sockets = sockets
        self.channels = channels
        self.raw_body: RawBody = raw_body
        self.use_schema_description = use_schema_description
        self.use_single_line_docstring = use_single_line_docstring
        self.describe_arguments = describe_arguments
        self.docstrings: dict[tuple[int, tuple[str, ...]], str] = {}

    def defaults(self, module: TargetModule) -> Plan:
        """Return the generated defaults of the clients."""
        arguments: list[Keyword] = []
        if self.plan.security_schemes:
            arguments.append(Keyword("security_schemes", f"{module.local('_generated', 'security')}.ROOT_SCHEMES"))
        name = module.local("_runtime.client.client", "ClientDefaults")
        if helpers := (*self.helpers, *self.streams, *self.sockets):
            value = stable_repr(tuple((spec.helper.name, spec.helper.kind) for spec in helpers))
            arguments.append(Keyword("helpers", value))
        if compresses(self.plan):
            arguments.append(Keyword("request_coding", module.local("_runtime.client.compression", "GZIP")))
        if (binder := _BINDERS.get(self.raw_body)) is not None:
            arguments.append(Keyword("bodies", module.local(*binder)))
        return Plan("_DEFAULTS", "", name, tuple(arguments))

    @staticmethod
    def _create(keywords: list[Parameter]) -> tuple[Keyword, ...]:
        """Return the settings keywords of the root's core creation, the helper keywords as its `HelperSettings`."""
        arguments = [Keyword(item.name, item.name) for item in keywords if item.name not in _HELPER_SETTINGS]
        if helpers := [
            keyword_argument(_HELPER_SETTINGS[item.name], item.name)
            for item in keywords
            if item.name in _HELPER_SETTINGS
        ]:
            arguments.append(Keyword("protocols", call_text("HelperSettings", helpers)))
        return tuple(arguments)

    def raw_annotation(self, module: TargetModule, prefix: str) -> str:
        """Return the body type `request_raw` takes: the bodies of the package's request media, else bytes."""
        match self.raw_body:
            case "multipart":
                return subscript_text(
                    module.local("bodies", f"{prefix}BodyInput"), (module.local("types", "JSONValue"),)
                )
            case "binary":
                return _binary_body(module, prefix)
            case _:
                pass
        return "bytes"

    def _settings(self, *, asynchronous: bool) -> tuple[tuple[str, str], ...]:
        """Return the helper settings record and the types the helper keywords name, with the modules they come from.

        The record comes first; the client module imports it where the root creates its core, and the types only for
        type checking.
        """
        options = "._runtime.protocols.options"
        names = [("HelperSettings", options), ("HelperOptions", options)]
        if _caches(self.helpers):
            names.append((twin_name("CacheStore", asynchronous=asynchronous), "._runtime.protocols.caches"))
        if _follows(self.helpers):
            names.append(("Origin", "._runtime.protocols.origins"))
        return tuple(names)

    def _keywords(self, module: TargetModule, *, asynchronous: bool, protocols: bool) -> tuple[list[Parameter], ...]:
        """Return the settings keywords of a root's constructor and of `with_options`: name, annotation, default.

        A root takes `compression` only when an operation declares gzip, `helper_defaults` only beside declared
        helpers, `cache_stores` only beside a cache helper, and `allowed_origins` only beside a helper following a
        server's URLs.
        """
        unset = module.local("_runtime.model_codecs.unset", "UNSET")
        native = module.module("httpx2")
        pairs = f"{subscript_text(module.name('collections.abc', 'Mapping'), ('str', 'str | None'))} | None"
        given = {
            "base_url": ("str | None", "None"),
            "server": (f"{module.local('options', 'ServerSelection')} | None", "None"),
            "timeout": (f"float | {native}.Timeout | {unset} | None", unset),
            "total_timeout": (f"float | {unset} | None", unset),
            "max_retries": ("int | None", "None"),
            "retry": (f"{module.local('options', 'RetryOptions')} | None", "None"),
            "default_headers": (pairs, "None"),
            "default_query": (pairs, "None"),
            "follow_redirects": ("bool | None", "None"),
            "auth": (f"{native}.Auth | {unset} | None", unset),
        }
        view = [Parameter(name, *given[name]) for name in VIEW_KEYWORDS]
        root = {
            **given,
            "total_timeout": ("float | None", "None"),
            "max_retries": ("int", "2"),
            "clock": (f"{module.local('options', 'Clock')} | None", "None"),
            "http_client": (f"{native}.{twin_name('Client', asynchronous=asynchronous)} | None", "None"),
        }
        if compresses(self.plan):
            gzip = subscript_text(module.name("typing", "Literal"), ('"gzip"',))
            root["compression"] = (f"{gzip} | None", '"gzip"')
        if protocols:
            root["helper_defaults"] = (
                f"{subscript_text(module.name('collections.abc', 'Mapping'), ('str', 'HelperOptions'))} | None",
                "None",
            )
        if _caches(self.helpers):
            store = twin_name("CacheStore", asynchronous=asynchronous)
            stores = subscript_text(module.name("collections.abc", "Mapping"), ("str", store))
            root["cache_stores"] = (f"{stores} | None", "None")
        if _follows(self.helpers):
            origins = subscript_text(module.name("collections.abc", "Sequence"), ("Origin",))
            root["allowed_origins"] = (f"{origins} | None", "None")
        client = [Parameter(name, *root[name]) for name in CLIENT_KEYWORDS if name in root]
        return client, view

    @staticmethod
    def _credential_annotation(module: TargetModule, kind: str) -> str:
        """Return the type of a credential argument of the scheme kind."""
        runtime = "_runtime.client.auth"
        if kind == "basic":
            return module.local(runtime, "UserPassword")
        secret = module.local(runtime, "Secret")
        return f"{secret} | {module.local(runtime, 'TokenSource')}" if kind == "bearer" else secret

    def client(self, *, asynchronous: bool) -> Templated:
        """Return a root client module: its constructor, lazy resource attributes, and close methods."""
        prefix = class_prefix(asynchronous=asynchronous)
        roots = [
            (
                resource,
                resource_class(resource.pascal, prefix),
                f".resources.{resource.namespace}._{_mode(asynchronous=asynchronous)}",
            )
            for resource in self.plan.roots
        ]
        names = {
            f"{prefix}Client",
            f"{prefix}ClientView",
            f"{prefix}ClientWithStreamingResponse",
            f"{prefix}ProtocolHelpers",
            "_DEFAULTS",
        }
        protocols = f"{prefix}ProtocolHelpers" if self.helpers or self.streams or self.sockets else None
        settings = self._settings(asynchronous=asynchronous) if protocols is not None else ()
        names.update(name for name, _ in settings)
        helpers_module = f".protocols.{'_async_helpers' if asynchronous else '_helpers'}"
        channels = [replace(channel, class_name=f"{prefix}{channel.class_name}") for channel in self.channels]
        names.update(channel.class_name for channel in channels)
        module = TargetModule(self.types, {*names, *(name for _, name, _ in roots)}, level=1)
        lazy = [(name, path) for _, name, path in roots]
        if protocols is not None:
            lazy.extend(((protocols, helpers_module), *settings[1:]))
        lazy.extend((channel.class_name, helpers_module) for channel in channels)
        core = module.local("_runtime.client.client", f"{prefix}ClientCore")
        client_keywords, view_keywords = self._keywords(module, asynchronous=asynchronous, protocols=bool(protocols))
        credentials = [
            Credential(item.name, self._credential_annotation(module, item.scheme.kind), json.dumps(item.scheme.name))
            for item in self.plan.credentials
        ]
        return templated(
            "client.jinja2",
            client_template.render_with_scope,
            asynchronous=asynchronous,
            docstring=f"The {_mode_word(asynchronous=asynchronous)} client of this package.",
            type_checking=module.name("typing", "TYPE_CHECKING") if lazy else "",
            lazy_imports=[LazyImport(path, name) for name, path in lazy],
            defaults=self.defaults(module),
            name=f"{prefix}Client",
            class_docstring=f"Call the operations of this API{' with asyncio' if asynchronous else ''} through HTTPX2.",
            core=core,
            view_keywords=view_keywords,
            client_keywords=client_keywords,
            credentials=credentials,
            create=self._create(client_keywords),
            scheme_credentials=module.local("_runtime.client.auth", "SchemeCredentials") if credentials else "",
            unset=module.local("_runtime.model_codecs.unset", "UNSET"),
            request_options=module.local("options", "RequestOptions"),
            cached_property=module.name("functools", "cached_property"),
            raw=module.local("responses", f"{prefix}RawResponse"),
            binary=self.raw_annotation(module, prefix),
            manager=module.name("contextlib", f"Abstract{prefix}ContextManager"),
            self_type=module.name("typing_extensions", "Self"),
            traceback=module.name("types", "TracebackType"),
            add_secondary=module.local("_runtime.client.errors", "add_secondary"),
            resources=[
                ClientResource(resource.parts[0], resource.namespace, name, path) for resource, name, path in roots
            ],
            protocols=protocols or "",
            channels=channels,
            protocols_module=helpers_module,
            helper_settings=settings[0][1] if settings else "",
            imports=module.imports(),
        )

    def resource_module(self, resource: ResourceSpec, prefix: str) -> TargetModule:
        """Return the name scope of a resource module, which defines the resource class and its views' classes."""
        return TargetModule(self.types, _resource_classes(resource, prefix), level=len(resource.parts) + 2)

    def summaries(self) -> Iterator[tuple[dict[str, object], tuple[str, ...]]]:
        """Yield how the README shows each operation, with the keywords a call of it gives, in operation order.

        The signature is the plain synchronous method's, spelled in the name scope of its resource module, and lists
        the keywords also when the method takes them unpacked. A call gives each required keyword, with `body=` for a
        required body that fields may replace.
        """
        modules = {resource.namespace: self.resource_module(resource, "") for resource in self.plan.resources}
        for spec in self.plan.operations:
            if spec.contract.id.kind == "channel":
                continue
            module = modules[spec.resource]
            overloads, implementation = self.branches(module, spec, asynchronous=False, view="plain")
            required = [item for item in implementation.parameters if item.default == "required"]
            keywords = [keyword_argument(item.name, _example(item, spec)) for item in required]
            if spec.body is not None and spec.body.required and all(item.name != "body" for item in required):
                keywords.append("body=...")
            yield (
                {
                    **_operation_summary(spec),
                    "signature": _stub(
                        spec.name, (item.record(module) for item in implementation.parameters), implementation.returns
                    ),
                    "overloads": bool(overloads),
                    "module": PurePosixPath("resources", *spec.resource.split("."), "_sync.py").as_posix(),
                },
                tuple(keywords),
            )

    def helper_keywords(self, spec: OperationSpec, *, body: bool) -> tuple[str, ...]:
        """Return the keywords a README's call of a protocol helper of an operation gives, as `summaries` does.

        The helper takes the operation's parameters, and a stream helper, with `body`, also its body, never its fields.
        The handshake of an AsyncAPI channel has no resource, so its keywords are spelled in the client's module.
        """
        resource = next((item for item in self.plan.resources if item.namespace == spec.resource), None)
        module = TargetModule(self.types, set(), level=1) if resource is None else self.resource_module(resource, "")
        arguments = self.call_shape(module, spec, asynchronous=False, body=body).arguments
        return tuple(
            keyword_argument(item.name, _example(item, spec)) for item in arguments if item.default == "required"
        )

    def call_shape(
        self,
        module: TargetModule,
        spec: OperationSpec,
        options: tuple[str, str] | None = None,
        *,
        asynchronous: bool,
        body: bool = True,
        skip: str | None = None,
    ) -> _CallShape:
        """Return what a protocol helper method of an operation takes: its parameters but `skip`, its body with `body`.

        It never takes the operation's fields. `options` names the helper's option keyword and class, taken before the
        request options, each None by default.
        """
        operation = replace(spec, fields=())
        parameters = [parameter for parameter in operation.parameters if parameter.python_name != skip]
        given = tuple(self.parameter(module, parameter) for parameter in parameters)
        sent = self.requests(module, operation, asynchronous=asynchronous)[1] if body else ()
        names = () if options is None else ((options[0], ".", options[1]), ("options", "..options", "RequestOptions"))
        keywords = tuple(
            Parameter(name, module.optional(module.name(source, kind)), "None") for name, source, kind in names
        )
        return _CallShape(
            tuple(parameter.python_name for parameter in parameters),
            (*given, *sent),
            sent,
            keywords,
            (*(argument.record(module) for argument in (*given, *sent)), *keywords),
            _route(operation),
        )

    def resource(self, resource: ResourceSpec, *, asynchronous: bool) -> Templated:
        """Return a resource module: the resource and its metadata, raw, and streaming views of every operation."""
        prefix = class_prefix(asynchronous=asynchronous)
        main = resource_class(resource.pascal, prefix)
        views: list[tuple[View, str, str, str]] = [
            (view, attribute, resource_class(resource.pascal, prefix, suffix), doc)
            for view, attribute, suffix, doc in _VIEWS
        ]
        module = self.resource_module(resource, prefix)
        cached = module.name("functools", "cached_property")
        attributes = [Member(attribute, name, f"The same operations, {doc}.") for _, attribute, name, doc in views]
        pascals = {item.namespace: item.pascal for item in self.plan.resources}
        for child in resource.children:
            name = child.rpartition(".")[2]
            class_name = resource_class(pascals[child], prefix)
            alias = module.name(f".{name}._{_mode(asynchronous=asynchronous)}", class_name)
            attributes.append(Member(name, alias, f"The {child} operations."))
        classes = [
            ResourceView(
                main,
                f"The {resource.namespace} operations.",
                tuple(attributes),
                tuple(
                    self.method(module, spec, asynchronous=asynchronous, view="plain") for spec in resource.operations
                ),
            )
        ]
        classes.extend(
            ResourceView(
                name,
                f"The {resource.namespace} operations, {doc}.",
                (),
                tuple(self.method(module, spec, asynchronous=asynchronous, view=view) for spec in resource.operations),
            )
            for view, _, name, doc in views
        )
        core = module.local("_runtime.client.client", f"{prefix}ClientCore")
        overloaded = any(method.overloads for view in classes for method in view.methods)
        kind = _mode_word(asynchronous=asynchronous)
        return templated(
            "resource.jinja2",
            resource_template.render_with_scope,
            docstring=f"The {kind} operations of the {resource.namespace} resource.",
            core=core,
            cached_property=cached,
            overload_decorator=module.name("typing", "overload") if overloaded else "",
            views=classes,
            imports=module.imports(),
        )

    def parameter(self, module: TargetModule, parameter: ParameterSpec) -> _Argument:
        """Return one argument of an operation method: optional ones default to their schema's default, or UNSET."""
        annotation = self.argument(module, parameter)
        if parameter.required:
            return _Argument(parameter.python_name, annotation)
        if (default := parameter.default) is None:
            return _Argument(parameter.python_name, annotation, "unset")
        return _Argument(parameter.python_name, annotation, "value", module.argument(default))

    def requests(
        self, module: TargetModule, spec: OperationSpec, *, asynchronous: bool
    ) -> tuple[list[_Variant], tuple[_Argument, ...]]:
        """Return the body signatures of an operation and the body keywords of its implementation.

        A binary body takes the bytes, file, path, and iterable inputs of the client's mode. A body declared in a
        media range such as image/* takes the concrete media type a call sends within it as any string, and a body
        without declared media takes nothing.
        """
        if (body := spec.body) is None:
            return [_Variant(())], ()
        literal = module.name("typing", "Literal")
        unset = "" if body.required else module.local("options", "UNSET")
        groups: dict[str, list[str]] = {}
        for media in body.media:
            groups.setdefault(self.body_surface(module, media, asynchronous=asynchronous), []).append(media.media_type)
        if not groups:
            nothing = (
                _Argument("body", module.local("options", "UNSET"), "unset"),
                _Argument("media_type", "None", "none"),
            )
            return [_Variant(nothing)], nothing

        def choices(entries: list[str]) -> str:
            return "str" if any(media_range(media) for media in entries) else _literal(literal, entries)

        def selecting(entries: list[str]) -> _Argument:
            if body.default in entries:
                return _Argument("media_type", module.optional(choices(entries)), "none")
            return _Argument("media_type", choices(entries))

        surfaces = module.union(*groups)
        every = choices([media for entries in groups.values() for media in entries])
        if spec.fields:
            return self.field_requests(module, spec, groups, selecting, every)
        implementation = (
            _Argument("body", surfaces) if body.required else _Argument("body", module.union(surfaces, unset), "unset"),
            _Argument("media_type", module.optional(every), "none"),
        )
        if len(groups) == 1 and (body.default is not None or body.required):
            surface, declared = next(iter(groups.items()))
            if body.default is None:
                single = (_Argument("body", surface), _Argument("media_type", choices(declared)))
                return [_Variant(single)], single
            return [_Variant(implementation)], implementation
        variants = [_Variant((_Argument("body", surface), selecting(media))) for surface, media in groups.items()]
        if not body.required:
            variants.append(_Variant((_Argument("body", unset, "unset"), _Argument("media_type", "None", "none"))))
        return variants, implementation

    def field_requests(
        self,
        module: TargetModule,
        spec: OperationSpec,
        groups: dict[str, list[str]],
        selecting: Callable[[list[str]], _Argument],
        every: str,
    ) -> tuple[list[_Variant], tuple[_Argument, ...]]:
        """Return the body signatures of an operation whose calls may give fields, and its implementation's keywords.

        A body signature takes each field argument as UNSET, a field signature takes the body as UNSET and its media's
        fields, and an optional body's signature taking nothing sends nothing. An optional body whose fields are all
        optional has one field signature for each of its fields, which that signature requires.
        """
        body = spec.body
        assert body is not None
        unset = module.local("options", "UNSET")
        omitted = tuple(_Argument(name, unset, "unset") for name in spec.field_names)
        variants = [
            _Variant((_Argument("body", surface), *omitted, selecting(media))) for surface, media in groups.items()
        ]
        shapes: dict[tuple[_Argument, ...], list[str]] = {}
        types: dict[str, list[TypeView]] = {}
        for branch in spec.fields:
            for field in branch.fields:
                types.setdefault(field.python_name, []).append(field.type)
            for arguments in self.field_signatures(module, spec, branch, witnessed=not body.required):
                shapes.setdefault(arguments, []).append(branch.media_type)
        unset_body = _Argument("body", unset, "unset")
        variants.extend(_Variant((unset_body, *arguments, selecting(media))) for arguments, media in shapes.items())
        if not body.required:
            variants.append(_Variant((unset_body, *omitted, _Argument("media_type", "None", "none"))))
        implementation = (
            _Argument("body", module.union(module.union(*groups), unset), "unset"),
            *(_Argument(name, module.union(_merged(module, types[name]), unset), "unset") for name in spec.field_names),
            _Argument("media_type", module.optional(every), "none"),
        )
        return variants, implementation

    @staticmethod
    def field_signatures(
        module: TargetModule, spec: OperationSpec, branch: FieldBranch, *, witnessed: bool
    ) -> list[tuple[_Argument, ...]]:
        """Return the field arguments of one media's field signatures, one for each field when witnessed ones must be.

        A field of another media takes only UNSET.
        """
        unset = module.local("options", "UNSET")
        present = {field.python_name: field for field in branch.fields}

        def argument(name: str) -> _Argument:
            if (field := present.get(name)) is None:
                return _Argument(name, unset, "unset")
            annotation = module.hint(field.type)
            return (
                _Argument(name, annotation)
                if field.required
                else _Argument(name, module.union(annotation, unset), "unset")
            )

        arguments = tuple(argument(name) for name in spec.field_names)
        if not witnessed or branch.required:
            return [arguments]
        return [
            tuple(
                _Argument(argument.name, module.hint(field.type)) if argument.name == field.python_name else argument
                for argument in arguments
            )
            for field in branch.fields
        ]

    def named(self, module: TargetModule, spec: OperationSpec, keys: tuple[_Key, ...]) -> str:
        """Return a union of success types, spelled by the operation's Response alias when it is every one of them."""
        if keys == (every := self.successes(spec)):
            return _response_type(module, spec)
        return self.union(module, keys, "" if every else module.name("typing_extensions", "Never"))

    def response_arguments(self, module: TargetModule, spec: OperationSpec) -> tuple[list[_Choice], _Choice]:
        """Return the response media arguments of each signature with its success types, and the implementation's."""
        declared = success_media(spec.responses)
        ranged = any(
            media_range(media.media_type)
            for response in spec.responses
            if response.success and not response.bodyless
            for media in response.media
        )
        default = self.successes(spec, spec.response_media_type)
        if not declared and not ranged:
            return [((), default)], ((), default)
        literal = module.name("typing", "Literal") if declared else ""
        groups: dict[tuple[_Key, ...], list[str]] = {}
        for media_type in declared:
            groups.setdefault(self.successes(spec, media_type), []).append(media_type)
        annotation = "str" if ranged else _literal(literal, declared)
        parameters = (_Argument("response_media_type", module.optional(annotation), "none"),)
        outcomes = set(groups)
        if ranged:
            outcomes.add(self.successes(spec))
        if outcomes == {default}:
            return [(parameters, default)], (parameters, default)
        variants: list[_Choice] = [((_Argument("response_media_type", "None", "none"),), default)]
        variants.extend(
            ((_Argument("response_media_type", _literal(literal, media)),), keys) for keys, media in groups.items()
        )
        if ranged:
            variants.append(((_Argument("response_media_type", "str"),), self.successes(spec)))
        return variants, (parameters, self.successes(spec))

    def branches(
        self,
        module: TargetModule,
        spec: OperationSpec,
        *,
        asynchronous: bool,
        view: View,
        returns: bool = True,
        arguments_elsewhere: bool = False,
    ) -> tuple[list[_Variant], _Variant]:
        """Return the overloads of an operation method in a view, none for a single signature, and its implementation.

        Raw and streaming views return the raw response whatever media answered, so only the body chooses overloads.
        Without returns, only the keyword arguments are spelled; when they are spelled elsewhere, the module imports
        none of their types.
        """
        spelling = TargetModule(self.types, level=module.level) if arguments_elsewhere else module
        arguments = tuple(self.parameter(spelling, parameter) for parameter in spec.parameters)
        options = _Argument("options", spelling.optional(spelling.local("options", "RequestOptions")), "none")
        bodies, body = self.requests(spelling, spec, asynchronous=asynchronous)
        choices, implementation = self.response_arguments(spelling, spec)
        if view in {"raw", "streaming"}:
            choices = [implementation]

        def result(keys: tuple[_Key, ...]) -> str:
            return self.result(module, spec, keys, asynchronous=asynchronous, view=view) if returns else ""

        overloads = (
            [
                _Variant((*arguments, *variant.parameters, *parameters, options), result(keys))
                for variant in bodies
                for parameters, keys in choices
            ]
            if len(bodies) * len(choices) > 1
            else []
        )
        return overloads, _Variant((*arguments, *body, *implementation[0], options), result(implementation[1]))

    def method(self, module: TargetModule, spec: OperationSpec, *, asynchronous: bool, view: View) -> Method:
        """Return one operation method of a view: its overloads by body and response media, then its implementation.

        An unpacked method takes each signature's keywords as a TypedDict and checks them as Python binds explicit ones.
        """
        overloads, implementation = self.branches(
            module, spec, asynchronous=asynchronous, view=view, arguments_elsewhere=self.records is not None
        )
        signatures = tuple(
            self.signature(module, variant, (spec.index, asynchronous, view, position))
            for position, variant in (*enumerate(overloads), (_IMPLEMENTATION, implementation))
        )
        check = ""
        values = None
        if self.records is not None:
            check = module.local("_generated.client_arguments", numbered("KEYWORDS", spec.index))
            values = {argument.name: argument.lookup(module) for argument in implementation.parameters}
        media = any(argument.name == "response_media_type" for argument in implementation.parameters)
        return Method(
            spec.name,
            view,
            asynchronous and view != "streaming",
            self.docstring(spec, tuple(argument.name for argument in implementation.parameters)),
            signatures[:-1],
            signatures[-1],
            check,
            _core_call(module, spec, media=media, values=values),
        )

    def docstring(self, spec: OperationSpec, names: tuple[str, ...]) -> str:
        """Return the docstring of an operation's methods, formatted once for every view of either client.

        `names` are the keyword arguments of the method, which `describe_arguments` documents, with the route when
        the docstring's head is not already the route (`operation_head`).
        """
        if (found := self.docstrings.get((spec.index, names))) is None:
            text = operation_docstring(
                spec.contract, schema=self.use_schema_description, verb=CLIENT.verb, description=spec.description
            )
            if self.describe_arguments:
                told = operation_head(spec.contract, schema=self.use_schema_description, description=spec.description)
                text = f"{text}\n\n{sections(spec, names, route=bool(told))}"
            found = self.docstrings[spec.index, names] = format_docstring(
                text, 8, use_single_line_docstring=self.use_single_line_docstring
            )
        return found

    def signature(self, module: TargetModule, variant: _Variant, branch: _Branch) -> Signature:
        """Return one signature of an operation method: an overload stub, or the head of its implementation."""
        if (records := self.records) is None:
            return Signature(tuple(argument.record(module) for argument in variant.parameters), "", variant.returns)
        record = module.local("_generated.client_arguments", records.names[branch])
        return Signature((), subscript_text(module.name("typing_extensions", "Unpack"), (record,)), variant.returns)

    def result(
        self, module: TargetModule, spec: OperationSpec, keys: tuple[_Key, ...], *, asynchronous: bool, view: View
    ) -> str:
        """Return what an operation method of a view returns when it answers with one of some success types."""
        prefix = class_prefix(asynchronous=asynchronous)
        match view:
            case "metadata":
                return subscript_text(module.local("responses", "Response"), (self.named(module, spec, keys),))
            case "raw":
                return module.local("responses", f"{prefix}RawResponse")
            case "streaming":
                manager = module.name("contextlib", f"Abstract{prefix}ContextManager")
                return subscript_text(manager, (module.local("responses", f"{prefix}RawResponse"),))
            case _:
                pass
        return self.named(module, spec, keys)


class _Records:
    """The TypedDicts that unpacked methods take: one for each distinct signature of an operation, shared by its views.

    Their names follow the operation's index and the order its signatures first appear, sync before asyncio, in the
    private module that also holds each operation's binding plan.
    """

    def __init__(self, resources: _Resources) -> None:
        """Spell the arguments of every signature of every operation in the module that defines the TypedDicts."""
        self.module = module = TargetModule(resources.types, level=2)
        self.names: dict[_Branch, str] = {}
        self.definitions: list[tuple[str, str, tuple[_Argument, ...]]] = []
        self.keywords: list[tuple[int, str, tuple[_Argument, ...]]] = []
        for spec in resources.plan.operations:
            shapes: dict[tuple[_Argument, ...], str] = {}
            for asynchronous in (False, True):
                for view in _SIGNATURE_VIEWS:
                    overloads, implementation = resources.branches(
                        module, spec, asynchronous=asynchronous, view=view, returns=False
                    )
                    for position, variant in (*enumerate(overloads), (_IMPLEMENTATION, implementation)):
                        if (name := shapes.get(variant.parameters)) is None:
                            name = shapes[variant.parameters] = f"Operation{spec.index}Arguments{len(shapes) or ''}"
                            self.definitions.append((name, spec.name, variant.parameters))
                        self.names[spec.index, asynchronous, view, position] = name
                    if (asynchronous, view) == (False, "plain"):
                        self.keywords.append((spec.index, spec.name, implementation.parameters))

    def source(self) -> Templated:
        """Return the private module of the TypedDicts and binding plans."""
        module = self.module
        typed_dict = module.name("typing_extensions", "TypedDict")
        records = [
            Record(
                name,
                typed_dict,
                f"The keyword arguments of one signature of {method}.",
                tuple(argument.key(module) for argument in arguments),
            )
            for name, method, arguments in self.definitions
        ]
        final, keywords = module.name("typing", "Final"), module.local("_runtime.client.arguments", "Keywords")
        plans = [
            Plan(
                numbered("KEYWORDS", index),
                final,
                keywords,
                (
                    Keyword("", stable_repr(method)),
                    Keyword("", stable_repr(tuple(argument.name for argument in arguments))),
                    Keyword("", stable_repr(tuple(item.name for item in arguments if item.default == "required"))),
                ),
            )
            for index, method, arguments in self.keywords
        ]
        return templated(
            "arguments.jinja2",
            arguments_template.render_with_scope,
            docstring="The keyword arguments that unpacked operation methods take, with how each binds them.",
            imports=module.imports(),
            records=records,
            keywords=plans,
        )


class _Types(_Typing):
    """Render each resource's types module: result aliases, HTTP errors, and header accessors."""

    def module(self, resource: ResourceSpec) -> Templated:
        """Return the types module of one resource, whose scope claims each operation's header constant."""
        reserved = {name for spec in resource.operations for name in exports(spec)}
        scope = NameScope(reserved)
        constants = {
            spec.name: scope.claim(header_constant(spec.name)) for spec in resource.operations if _header_names(spec)
        }
        module = TargetModule(self.types, (*reserved, *constants.values()), level=len(resource.parts) + 2)
        type_alias = module.name("typing", "TypeAlias")
        aliases = [self.alias(module, spec, constants.get(spec.name)) for spec in resource.operations]
        overloaded = any(alias.headers is not None and alias.headers.overloads for alias in aliases)
        return templated(
            "types.jinja2",
            types_template.render_with_scope,
            docstring=f"The result types and header accessors of the {resource.namespace} operations.",
            type_alias=type_alias,
            overload_decorator=module.name("typing", "overload") if overloaded else "",
            aliases=aliases,
            imports=module.imports(),
        )

    def alias(self, module: TargetModule, spec: OperationSpec, constant: str | None) -> Alias:
        """Return one operation's response alias, with its header decoders and accessor when it declares headers.

        ``constant`` names the header decoders of an operation that declares headers.
        """
        successes = self.union(module, self.successes(spec), "None")
        headers = None if constant is None else self.header_accessor(module, spec, _header_names(spec), constant)
        return Alias(response_alias(spec.pascal), successes, headers)

    def header_accessor(self, module: TargetModule, spec: OperationSpec, headers: _Headers, constant: str) -> Headers:
        """Return one operation's header decoders, held by ``constant``, and its typed accessor function."""
        unset = module.local("options", "UNSET")
        results, every, entries = self.header_entries(module, headers)
        missing = any(not header.required for _, branches in headers.values() for _, header in branches)
        decoders = module.local(_CODECS, "ResponseHeaders")
        absent = unset if missing else module.name("typing_extensions", "Never")
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(decoders, (module.union(*every), absent)),)
        )
        statuses = set_display(stable_repr(response.status) for response in spec.responses)
        info = module.local("responses", "ResponseInfo")
        literal = module.name("typing", "Literal")
        overloads = (
            tuple(
                HeaderOverload(subscript_text(literal, (stable_repr(spelling),)), result)
                for spelling, result in results.items()
            )
            if len(results) > 1
            else ()
        )
        return Headers(
            constant=constant,
            annotation=annotation,
            decoders=decoders,
            operation_id=stable_repr(spec.operation_id),
            statuses=f"frozenset({statuses})",
            entries=tuple_display(entries),
            function=header_decoder(spec.name),
            info=info,
            overloads=overloads,
            name=_literal(literal, results),
            returns=module.union(*every, *((unset,) if missing else ())),
            docstring=f"Decode one declared response header of {spec.name} from a response's metadata.",
        )

    def header_entries(self, module: TargetModule, headers: _Headers) -> tuple[dict[str, str], list[str], list[str]]:
        """Return each header's result type, every value type, and each header's declarations by status."""
        unset = module.local("options", "UNSET")
        results: dict[str, str] = {}
        every: list[str] = []
        entries: list[str] = []
        for spelling, branches in headers.values():
            kinds = [self.surface(module, "json", header.use) for _, header in branches]
            optional = not all(header.required for _, header in branches)
            every.extend(kinds)
            results[spelling] = module.union(*kinds, *((unset,) if optional else ()))
            declared = tuple_display(
                f"({stable_repr(response.status)}, {self.header_branch(module, header)})"
                for response, header in branches
            )
            entries.append(f"({stable_repr(spelling)}, {declared})")
        return results, every, entries

    def header_branch(self, module: TargetModule, header: HeaderSpec) -> str:
        """Return the HeaderBranch constructor of one status's declaration of a header."""
        assert header.use is not None
        missing = "required_header" if header.required else "optional_header"
        return call_text(
            module.local(_CODECS, "HeaderBranch"),
            (
                f"plan={parameter_plan(module.local, header.plan)}",
                f"codec={self.codec(module, header.use)}",
                f"missing={module.local(_CODECS, missing)}",
            ),
        )


class _Security:
    """Render immutable security declarations without importing codecs or models."""

    def __init__(self, plan: ClientPlan, types: TypeNames) -> None:
        """Share structurally equal schemes across root and operation catalogues."""
        self.plan = plan
        self.types = types
        self.schemes = dict.fromkeys((
            *plan.security_schemes,
            *(scheme for spec in plan.operations if spec.security is not None for scheme in spec.security.schemes),
        ))
        self.names = {scheme: f"_SCHEME_{index}" for index, scheme in enumerate(self.schemes)}

    def source(self) -> Templated:
        """Return the typed root catalogue and each declared operation binding."""
        module = TargetModule(self.types, {"ROOT_SCHEMES", *self.names.values()}, level=2)
        runtime = "_runtime.client.security"
        final = module.name("typing", "Final")
        schemes = [record_plan(module.local, name, final, scheme) for scheme, name in self.names.items()]
        root_annotation = subscript_text(
            final, (subscript_text("tuple", (module.local(runtime, "SecuritySchemeEntry"), "...")),)
        )

        def spelled(name: str, value: Any) -> str:
            match name:
                case "scheme":
                    return self.names[value]
                case "schemes":
                    return tuple_display(self.names[scheme] for scheme in value)
                case "alternatives":
                    return tuple_display(
                        tuple_display(runtime_record(module.local, item, spelled) for item in alternative)
                        for alternative in value
                    )
            return stable_repr(value)

        operations = [
            record_plan(module.local, numbered("OPERATION", spec.index), final, binding, spelled)
            for spec in self.plan.operations
            if (binding := spec.security) is not None
        ]
        return templated(
            "security.jinja2",
            security_template.render_with_scope,
            docstring="Immutable security catalogues and ordered operation requirements.",
            imports=module.imports(),
            schemes=schemes,
            root_annotation=root_annotation,
            root=[self.names[scheme] for scheme in self.plan.security_schemes],
            operations=operations,
        )


class _Tools:
    """Render the tool table: each tool's plan, with the codecs of its arguments and result and its search text."""

    def __init__(self, resources: _Resources, tools: tuple[ToolSpec, ...], codecs: ClientCodecs) -> None:
        """Keep the resources that spell the signatures, the tools, and the codecs of the package's backend."""
        self.resources = resources
        self.tools = tools
        self.codecs = codecs

    def module(self) -> Templated:
        """Return the module of the tool plans, in operation order."""
        module = TargetModule(self.resources.types, {"TOOLS"}, level=2)
        table = "_runtime.client.tools"
        plan, argument = module.local(table, "ToolPlan"), module.local(table, "ToolArgument")
        plans = [self.plan(module, tool, plan, argument) for tool in self.tools]
        return templated(
            "tools.jinja2",
            tools_template.render_with_scope,
            docstring="The tools of this package's operations; regenerate them instead of editing.",
            annotation=subscript_text(module.name("typing", "Final"), (f"tuple[{plan}, ...]",)),
            imports=module.imports(),
            tools=plans,
        )

    def plan(self, module: TargetModule, tool: ToolSpec, plan: str, argument: str) -> Plan:
        """Return one tool's plan: its name, method, route, tags, text, promises, arguments, and result codec."""
        spec = tool.operation
        found = tags(spec.contract)
        entries = (
            ("name", stable_repr(tool.name)),
            ("resource", stable_repr(spec.resource)),
            ("method", stable_repr(spec.name)),
            ("route", stable_repr(_label(spec.contract))),
            *((("tags", tuple_display(map(stable_repr, found))),) if found else ()),
            ("description", stable_repr(tool.description)),
            ("signature", stable_repr(self.signature(tool))),
            *((("safe", "True"),) if tool.safe else ()),
            *((("idempotent", "True"),) if tool.idempotent else ()),
            *(
                (
                    (
                        "arguments",
                        tuple_display(
                            _call(
                                argument,
                                (
                                    ("name", stable_repr(item.name)),
                                    ("codec", self.resources.codec(module, item.use)),
                                    *((("required", "True"),) if item.required else ()),
                                    *((("description", stable_repr(item.description)),) if item.description else ()),
                                ),
                            )
                            for item in tool.arguments
                        ),
                    ),
                )
                if tool.arguments
                else ()
            ),
            *((("media_type", stable_repr(tool.media_type)),) if tool.media_type is not None else ()),
            ("result", self.result(module, spec)),
        )
        return Plan(tool.name, "", plan, _arguments(entries))

    def result(self, module: TargetModule, spec: OperationSpec) -> str:
        """Return the codec of an operation's result type, the type its method returns, by the backend's codec class.

        The class is subscripted with the type, which its constructor cannot infer from a type form, and the codec
        writes the extra members of Pydantic dataclasses when the codec of a success body does.
        """
        runtime = self.codecs.runtime
        uses = {
            media.use.id
            for response in spec.responses
            if response.success
            for media in response.media
            if media.use is not None
        }
        extras = any(item.extras for item in self.codecs.uses if item.use in uses)
        result = _response_type(module, spec)
        return call_text(
            subscript_text(module.local(codec_module(runtime.module), runtime.codec), (result,)),
            (result, *((module.local(EXTRAS.module, EXTRAS.serializer),) if extras else ())),
        )

    def signature(self, tool: ToolSpec) -> str:
        """Return a tool's signature as the README spells its method's: its arguments as keywords, and its result."""
        spec = tool.operation
        resource = next(item for item in self.resources.plan.resources if item.namespace == spec.resource)
        module = self.resources.resource_module(resource, "")
        names = {item.name for item in tool.arguments}
        parameters = [
            self.resources.parameter(module, parameter).record(module)
            for parameter in spec.parameters
            if parameter.python_name in names
        ]
        if (body := next((item for item in tool.arguments if item.name == "body"), None)) is not None:
            assert body.use.type is not None
            surface = module.hint(body.use.type)
            unset = module.local("options", "UNSET")
            parameters.append(
                Parameter("body", surface) if body.required else Parameter("body", module.union(surface, unset), unset)
            )
        returns = _response_type(module, spec)
        return _stub(tool.name, parameters, returns) if parameters else f"def {tool.name}() -> {returns}: ..."


class _Registry(_Typing):
    """Render the operation registry: each operation's servers, parameters, body, and response decoder."""

    def module(self) -> Templated:
        servers: dict[tuple[ServerSpec, ...], str] = {}
        for spec in self.plan.operations:
            servers.setdefault(spec.servers, f"_SERVERS_{len(servers)}")
        reserved = {*(numbered("OPERATION", spec.index) for spec in self.plan.operations), *servers.values()}
        module = TargetModule(self.types, reserved, level=1)
        final = module.name("typing", "Final")
        constants = [Constant(name, final, self.servers(module, specs)) for specs, name in servers.items()]
        plan = module.local(_RUNTIME, "OperationPlan")
        operations = []
        for spec in self.plan.operations:
            response = _response_type(module, spec)
            annotation = subscript_text(final, (subscript_text(plan, (response,)),))
            arguments = self.operation(module, spec, servers[spec.servers])
            operations.append(Plan(numbered("OPERATION", spec.index), annotation, plan, arguments))
        return templated(
            "operations.jinja2",
            operations_template.render_with_scope,
            docstring="The operation registry of this package; regenerate it instead of editing.",
            imports=module.imports(),
            servers=constants,
            operations=operations,
        )

    @staticmethod
    def servers(module: TargetModule, specs: tuple[ServerSpec, ...]) -> str:
        """Return the tuple of one operation's servers."""
        return tuple_display(
            runtime_record(
                module.local,
                ServerPlan(
                    url=server.url,
                    variables=tuple(
                        ServerVariable(name=name, default=default, enum=enum)
                        for name, default, enum in server.variables
                    ),
                ),
            )
            for server in specs
        )

    def operation(self, module: TargetModule, spec: OperationSpec, servers: str) -> tuple[Keyword, ...]:
        """Return the keywords of the OperationPlan constructor of one operation."""
        entries: list[tuple[str, str]] = [
            ("operation_id", stable_repr(spec.operation_id)),
            ("method", stable_repr(spec.contract.method.upper())),
            ("path", stable_repr(_sent_path(spec.contract.path))),
            ("servers", servers),
            ("responses", self.decoder(module, spec)),
        ]
        if spec.parameters:
            entries.append(("parameters", tuple_display(self.parameter(module, item) for item in spec.parameters)))
        if (body := spec.body) is not None:
            media = tuple_display(self.media(module, item) for item in body.media)
            fields: list[tuple[str, str]] = [("media", media)]
            if body.default is not None:
                fields.append(("default", stable_repr(body.default)))
            if body.required:
                fields.append(("required", "True"))
            entries.append(("body", _call(module.local(_RUNTIME, "RequestBody"), fields)))
        if spec.request_id_header is not None:
            entries.append(("request_id_header", stable_repr(spec.request_id_header)))
        if spec.response_media_type is not None:
            entries.append(("response_media_type", stable_repr(spec.response_media_type)))
        entries.extend(self.retry_metadata(module, spec))
        if spec.security is not None:
            entries.append((
                "security",
                f"{module.local('_generated', 'security')}.{numbered('OPERATION', spec.index)}",
            ))
        if spec.auth_challenge_less_401:
            entries.append(("auth_challenge_less_401", "True"))
        if spec.accepted_content_encodings:
            entries.append((
                "accepted_content_encodings",
                stable_repr(tuple(spec.accepted_content_encodings)),
            ))
        if spec.fields:
            entries.append(("fields", self.field_arguments(module, spec)))
        return _arguments(entries)

    @staticmethod
    def retry_metadata(module: TargetModule, spec: OperationSpec) -> list[tuple[str, str]]:
        """Return the explicit operation retry contract without inferring key or vendor declarations."""
        entries: list[tuple[str, str]] = []
        if spec.retry_safety != "method_default":
            entries.append(("retry_safety", stable_repr(spec.retry_safety)))
        if (idempotency := spec.idempotency) is not None:
            entries.append((
                "idempotency",
                runtime_record(module.local, IdempotencyPlan(header_name=idempotency.header_name)),
            ))
        entries.extend(
            (name, stable_repr(header))
            for name in ("retry_after_ms_header", "should_retry_header")
            if (header := getattr(spec, name)) is not None
        )
        return entries

    @staticmethod
    def field_arguments(module: TargetModule, spec: OperationSpec) -> str:
        """Return the FieldArguments constructor of an operation: each media's fields by their argument positions."""
        names = spec.field_names
        positions = {name: index for index, name in enumerate(names)}
        media = tuple(
            BodyFields(
                media_type=branch.media_type,
                fields=tuple(
                    (positions[field.python_name], field.wire_name, field.required) for field in branch.fields
                ),
            )
            for branch in spec.fields
        )
        return runtime_record(module.local, FieldArguments(method=spec.name, names=names, media=media))

    def parameter(self, module: TargetModule, parameter: ParameterSpec) -> str:
        """Return the ParameterSpec constructor of one parameter."""
        entries: list[tuple[str, str]] = [("plan", parameter_plan(module.local, parameter.plan))]
        if (use := parameter.use) is not None and use.id in self.accessors:
            entries.append(("codec", self.codec(module, use)))
            if parameter.converts:
                entries.append(("converts", "True"))
        return _call(module.local(_RUNTIME, "ParameterSpec"), entries)

    def media(self, module: TargetModule, media: MediaSpec) -> str:
        """Return the BodyMedia constructor of one request media type, a form-data one with its form encoder.

        `null` marks the JSON media whose body type takes null, which sends None as JSON null.
        """
        kind = media.kind
        entries: list[tuple[str, str]] = [("media_type", stable_repr(media.media_type)), ("kind", stable_repr(kind))]
        if media.null:
            entries.append(("null", "True"))
        form: list[tuple[str, str]] = []
        if media.members is not None:
            form.append(("parts", tuple_display(self.sent_plan(module, part) for part in media.members)))
            if media.extra is not None:
                form.append(("additional", self.sent_plan(module, media.extra)))
        elif (use := coded_use(kind, media.use)) is not None and use.id in self.accessors:
            entries.append(("codec", self.codec(module, use)))
            if kind == "multipart":
                form.extend((("members", "True"), *self.multipart_members(module, media)))
            elif kind != "binary":
                entries.extend(self.form(module, media))
        if kind == "multipart":
            entries.append(("form", _call(module.local("_runtime.client.multipart", "MultipartForm"), form)))
        return _call(module.local(_RUNTIME, "BodyMedia"), entries)

    def sent_plan(self, module: TargetModule, part: PartSpec) -> str:
        """Return the PartPlan constructor of one member of a body sent as parts."""
        plan = part.plan
        return _call(
            module.local("_runtime.client.parts", "PartPlan"),
            (
                ("", stable_repr(plan.name)),
                *((("", stable_repr(plan.kind)),) if plan.kind == "json" else ()),
                *((("repeated", "True"),) if plan.repeated else ()),
                *((("text", "True"),) if plan.text else ()),
                *((("codec", self.codec(module, part.use)),) if part.use is not None else ()),
                *((("content_types", stable_repr(tuple(plan.content_types))),) if plan.content_types else ()),
                *((("style", parameter_plan(module.local, plan.style)),) if plan.style is not None else ()),
            ),
        )

    @staticmethod
    def form(module: TargetModule, media: MediaSpec) -> list[tuple[str, str]]:
        """Return the member plan keywords of a URL-encoded media type."""
        entries: list[tuple[str, str]] = []
        if media.fields:
            entries.append(("fields", tuple_display(member_plan(module.local, item) for item in media.fields)))
        if media.additional is not None:
            entries.append(("additional", member_plan(module.local, media.additional)))
        if media.encoded:
            entries.append(("encoded", tuple_display(parameter_plan(module.local, item) for item in media.encoded)))
        return entries

    @staticmethod
    def multipart_members(module: TargetModule, media: MediaSpec) -> list[tuple[str, str]]:
        """Return the keywords of a form-data media type whose members its codec writes: JSON, media, and styles."""
        entries: list[tuple[str, str]] = []
        if media.parts:
            entries.append(("parts", tuple_display(member_plan(module.local, item) for item in media.parts)))
        if media.additional_part is not None:
            entries.append(("additional", member_plan(module.local, media.additional_part)))
        if media.content_types:
            entries.append(("content_types", stable_repr(tuple(media.content_types))))
        if media.encoded:
            entries.append(("encoded", tuple_display(parameter_plan(module.local, item) for item in media.encoded)))
        return entries

    def decoder(self, module: TargetModule, spec: OperationSpec) -> str:
        """Return the ResponseDecoder constructor of one operation."""
        success = [branch for item in spec.responses if item.success for branch in self.branches(module, item)]
        errors = [branch for item in spec.responses if item.error for branch in self.branches(module, item)]
        entries: list[tuple[str, str]] = [
            ("", tuple_display(success)),
            ("", tuple_display(errors)),
        ]
        if spec.success_statuses:
            entries.append(("success_statuses", f"frozenset({set_display(map(str, spec.success_statuses))})"))
        if spec.head:
            entries.append(("head", "True"))
        return _call(module.local(_RUNTIME, "ResponseDecoder"), entries)

    def branches(self, module: TargetModule, response: ResponseSpec) -> list[str]:
        """Return the branches of one declared response: one per media type, or one without a body."""
        status = stable_repr(response.status)
        if response.bodyless or not response.media:
            return [f"{module.local(_RUNTIME, 'empty_branch')}({status})"]
        branches: list[str] = []
        for media in response.media:
            media_type = stable_repr(media.media_type)
            if media.kind == "binary":
                checked = () if (use := coded_use(media.kind, media.use)) is None else (("", self.codec(module, use)),)
                branches.append(
                    _call(module.local(_RUNTIME, "binary_branch"), (("", status), ("", media_type), *checked))
                )
            elif media.members is not None:
                branches.append(self.parts_branch(module, status, media))
            elif media.use is None or media.use.id not in self.accessors:
                runtime, name = {
                    "json": (_RUNTIME, "wire_branch"),
                    "text": (_RUNTIME, "text_branch"),
                    "multipart": (_PARTS, "multipart_branch"),
                }.get(media.kind, (_RUNTIME, "form_branch"))
                branches.append(f"{module.local(runtime, name)}({status}, {media_type})")
            elif media.kind == "multipart":
                entries: list[tuple[str, str]] = [
                    ("", status),
                    ("", media_type),
                    ("", self.codec(module, media.use)),
                    ("", tuple_display(member_plan(module.local, item) for item in media.parts)),
                ]
                if media.additional_part is not None:
                    entries.append(("", member_plan(module.local, media.additional_part)))
                branches.append(_call(module.local(_PARTS, "object_branch"), entries))
            else:
                entries = [
                    ("", status),
                    ("", media_type),
                    ("", stable_repr(media.kind)),
                    ("", self.codec(module, media.use)),
                    *self.form(module, media),
                ]
                branches.append(_call(module.local(_RUNTIME, "model_branch"), entries))
        return branches

    def parts_branch(self, module: TargetModule, status: str, media: MediaSpec) -> str:
        """Return the branch of a form-data response with file parts: its reader of each member's parts."""
        reader = subscript_text(module.local(_PARTS, "PartsReader"), (self.values(module, self.parts(media)),))
        entries: list[tuple[str, str]] = [
            ("", tuple_display(self.read_part(module, part) for part in media.members or ()))
        ]
        if media.extra is not None:
            entries.append(("additional", self.read_part(module, media.extra)))
        return _call(
            module.local(_PARTS, "parts_branch"),
            (("", status), ("", stable_repr(media.media_type)), ("", _call(reader, entries))),
        )

    def read_part(self, module: TargetModule, part: PartSpec) -> str:
        """Return the PartDecoder of one member of a response read as parts: its bytes, or its codec's value."""
        plan = part.plan
        flags = [
            (flag, "True")
            for flag, value in (
                ("repeated", plan.repeated),
                ("required", part.required),
                ("excluded", part.excluded),
            )
            if value
        ]
        if part.use is None:
            return _call(module.local(_PARTS, "file_part"), (("", stable_repr(plan.name)), *flags))
        codec = self.codec(module, part.use)
        return _call(
            module.local(_PARTS, "value_part"),
            (("", stable_repr(plan.name)), ("", stable_repr(plan.kind)), ("", codec), *flags),
        )


_HELPER_SETTINGS: Final = {
    "helper_defaults": "defaults",
    "cache_stores": "cache_stores",
    "allowed_origins": "allowed_origins",
}
_STREAM_KINDS: Final = {"sse": "event stream", "ndjson": "NDJSON stream"}
_PAGE_CALLS: Final = ("first_page", "iterate_pages", "following_page", "resume_pages")
_POLLING: Final = "_runtime.protocols.polling"
_UPLOADS: Final = "_runtime.protocols.uploads"
_STREAMS: Final = "_runtime.protocols.streams"
_CHANNEL_KINDS: Final = {"websocket": "WebSocket", "sse": "server-sent event"}
"""How a docstring names an AsyncAPI channel, by the kind of the helper that opens it."""
_CACHE: Final = "_runtime.protocols.cache"


def _helper_class(name: str, kind: str, python_version: PythonVersion) -> str:
    """Return the class of a helper, after those of the namespaces its dotted name opens."""
    *_, (_, class_name) = helper_classes(name, kind, python_version)
    return class_name


def _helper_noun(kind: str) -> str:
    """Return what the docstrings of a package call one helper of a kind: the kind's label, then `helper`."""
    return f"{HELPER_KINDS[kind].label} helper"


def _helper_options(kind: str) -> tuple[str, str]:
    """Return the keyword a helper kind's methods take its options by, and the runtime class of those options."""
    return HELPER_KINDS[kind].options, _KIND_OPTIONS[kind].__name__


def _helper_plan(module: TargetModule, family: Numbered, index: int) -> str:
    """Return a constant of the helper plans module as a helpers module spells it."""
    return f"{module.name('.', '_plans')}.{numbered(family, index)}"


def _checkpoint(module: TargetModule) -> Parameter:
    """Return the parameter a helper's resume method takes a checkpoint by: the JSON value the helper saved."""
    return Parameter("state", module.local("_runtime.model_codecs.media", "JSONValue"))


class _Helpers:  # noqa: PLR0904 - It renders every helper kind of a package.
    """Render the protocol helpers of a client package: their plans and their sync and asyncio namespaces."""

    def __init__(self, resources: _Resources, fingerprints: Mapping[str, str], python_version: PythonVersion) -> None:
        """Keep the resources' typing context, its helpers, each helper's contract fingerprint, and the target."""
        self.resources = resources
        self.helpers = resources.helpers
        self.streams = resources.streams
        self.sockets = resources.sockets
        self.fingerprints = fingerprints
        self.python_version = python_version

    @staticmethod
    def result(module: TargetModule, spec: PollingSpec) -> str:
        """Return the type of a polling helper's result: the fetch's response, the inline value's, or None."""
        return _result_type(module, spec.fetch, spec.value)

    def plans(self) -> Templated:
        """Return the module of every helper's accessors and plan, then each stream and WebSocket helper's plan."""
        families: tuple[Numbered, ...] = ("PLAN", "CANCEL", "_items", "_result", "_immediate")
        streams, sockets = self.streams, self.sockets
        module = TargetModule(
            self.resources.types,
            {
                *(numbered(family, index) for index in range(len(self.helpers)) for family in families),
                *(numbered("STREAM", index) for index in range(len(streams))),
                *(numbered("SOCKET", index) for index in range(len(sockets))),
            },
            level=2,
        )
        accessors: list[Accessor] = []
        plans: list[Plan] = []
        for index, spec in enumerate(self.helpers):
            if isinstance(spec, PollingSpec):
                self.polling(module, index, spec, accessors, plans)
            elif isinstance(spec, UploadSpec):
                plans.append(self.upload(module, index, spec))
            elif isinstance(spec, CacheSpec):
                plans.append(self.cache(module, index, spec))
            else:
                accessors.append(self.items(module, index, spec))
                plans.append(self.plan(module, index, spec))
        plans.extend(self.stream_plan(module, index, spec) for index, spec in enumerate(streams))
        plans.extend(self.socket_plan(module, index, spec) for index, spec in enumerate(sockets))
        kinds = sorted({
            *(spec.helper.kind for spec in self.helpers),
            *(("stream",) if streams else ()),
            *(("WebSocket",) if sockets else ()),
        })
        return templated(
            "helper_plans.jinja2",
            helper_plans_template.render_with_scope,
            docstring=(
                f"The plans of this package's {kinds[0] if len(kinds) == 1 else 'protocol'} helpers; regenerate them "
                "instead of editing."
            ),
            imports=module.imports(),
            accessors=accessors,
            plans=plans,
        )

    def cache(self, module: TargetModule, index: int, spec: CacheSpec) -> Plan:
        """Return a cache helper's plan, naming only settings it declares."""
        helper = spec.helper
        tree = helper.tree
        plan = module.local(_CACHE, "CachePlan")
        entries = [
            ("helper_id", stable_repr(helper.name)),
            *self.linked(module, spec.operation),
            ("validator", stable_repr(tree["validator"])),
            ("authenticated", stable_repr(tree["authenticated"])),
            ("fingerprint", stable_repr(self.fingerprints[helper.name])),
        ]
        if (statuses := tuple(tree["statuses"])) != CACHED_STATUSES:
            entries.append(("statuses", f"frozenset({stable_repr(statuses)})"))
        if names := sorted({name.lower() for name in tree["vary_allowlist"]}):
            entries.append(("vary_allowlist", f"frozenset({stable_repr(tuple(names))})"))
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(plan, (_response_type(module, spec.operation),)),)
        )
        return Plan(numbered("PLAN", index), annotation, plan, _arguments(entries))

    def items(self, module: TargetModule, index: int, spec: PaginationSpec) -> Accessor:
        returns = module.optional(module.sequence(module.hint(spec.item)))
        what = f"the items of one page of {spec.helper.name}"
        return self.accessor(
            module, numbered("_items", index), _response_type(module, spec.operation), returns, what, spec.steps
        )

    @staticmethod
    def accessor(  # noqa: PLR0917
        module: TargetModule, name: str, data: str, returns: str, what: str, steps: tuple[ItemStep, ...]
    ) -> Accessor:
        """Return a typed accessor reading a value through its steps, returning None where an optional step is None."""
        checks: list[Check] = []
        expression, last = "data", len(steps) - 1
        for position, step in enumerate(steps):
            match step.kind:
                case "key":
                    expression = f"{expression}[{stable_repr(step.name)}]"
                case "get":
                    expression = f"{expression}.get({stable_repr(step.name)})"
                case _:
                    expression = f"{expression}.{step.name}"
            if (step.none and position < last) or step.unset or step.missing:
                value = f"value_{position}"
                unset = module.name("msgspec", "UnsetType") if step.unset else ""
                missing = module.name("pydantic", "MISSING") if step.missing else ""
                checks.append(Check(value, expression, step.none, unset, missing))
                expression = value
        return Accessor(name, data, returns, f"Return {what}.", tuple(checks), expression)

    @staticmethod
    def selector(module: TargetModule, selector: Mapping[str, Any]) -> str:
        """Return the runtime record of a selector."""
        return runtime_record(module.local, selector_record(selector))

    @staticmethod
    def target(module: TargetModule, target: Mapping[str, Any]) -> str:
        """Return the runtime record of a request target."""
        return runtime_record(module.local, target_record(target))

    def binding(self, module: TargetModule, binding: Mapping[str, Any]) -> str:
        """Return the runtime record of a helper's binding: its target, and its literal or its source and selector."""
        value = binding["value"]
        entries = [("target", self.target(module, binding["target"]))]
        if "literal" in value:
            entries.append(("literal", stable_repr(_wire(value["literal"]))))
        else:
            entries.extend((
                ("source", stable_repr(value["source"])),
                ("selector", self.selector(module, value["selector"])),
            ))
        return _call(module.local("_runtime.protocols.pagination", "PageBinding"), entries)

    def bindings(self, module: TargetModule, bindings: list[Mapping[str, Any]]) -> str:
        """Return the tuple of a helper's bindings."""
        return tuple_display([self.binding(module, item) for item in bindings])

    @staticmethod
    def continuation(module: TargetModule, spec: PaginationSpec) -> str:
        """Return the runtime record of a helper's cursor, offset, page-number, next-URL, or Link continuation."""
        continuation = spec.continuation
        if (kind := continuation["kind"]) == "link":
            plan = pagination.LinkPlan(header=continuation["header"], rel=continuation["rel"])
        elif kind in COUNTED_CONTINUATIONS:
            read = selector_record(continuation[evidence := spec.evidence])
            plan = pagination.CountPlan(
                kind=kind,
                write=target_record(continuation["write"]),
                first=continuation["first"],
                step=continuation["step"].get("literal"),
                has_more=read if evidence == "has_more" else None,
                total=read if evidence == "total" else None,
            )
        else:
            ends = [end["kind"] for end in continuation["end"]]
            values = tuple(end["value"] for end in continuation["end"] if end["kind"] == "value")
            read = selector_record(continuation["read"])
            plan = (
                pagination.CursorPlan(
                    read=read,
                    write=target_record(continuation["write"]),
                    end_missing="missing" in ends,
                    end_null="null" in ends,
                    end_values=values,
                    empty_string_ends=continuation["empty_string"] == "end",
                )
                if kind == "cursor"
                else pagination.NextUrlPlan(
                    read=read,
                    end_missing="missing" in ends,
                    end_null="null" in ends,
                    end_values=values,
                    repeat_request_body=continuation["repeat_request_body"],
                )
            )
        return runtime_record(module.local, plan)

    def plan(self, module: TargetModule, index: int, spec: PaginationSpec) -> Plan:
        """Return a helper's plan: its identity, operation, items, continuation, fingerprint, and bindings."""
        helper = spec.helper
        plan = module.local("_runtime.protocols.pagination", "PaginationPlan")
        entries = [
            ("helper_id", stable_repr(helper.name)),
            *self.linked(module, spec.operation),
            ("items", numbered("_items", index)),
            ("items_selector", self.selector(module, helper.tree["items"])),
            ("continuation", self.continuation(module, spec)),
            ("fingerprint", stable_repr(self.fingerprints[helper.name])),
            *((("bindings", self.bindings(module, bindings)),) if (bindings := helper.tree["bindings"]) else ()),
        ]
        page = _response_type(module, spec.operation)
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(plan, (module.hint(spec.item), page)),)
        )
        return Plan(numbered("PLAN", index), annotation, plan, _arguments(entries))

    @staticmethod
    def linked(
        module: TargetModule, operation: OperationSpec, keys: tuple[str, str] = ("operation", "call")
    ) -> tuple[tuple[str, str], tuple[str, str]]:
        """Return the keywords of a plan naming an operation: its runtime reference, then its registry plan."""
        reference = module.local("_runtime.protocols.references", "OperationRef")
        return (
            (keys[0], f"{reference}(pointer={stable_repr(operation.contract.id.use_site.pointer)})"),
            (keys[1], _operation_plan(module, operation.index)),
        )

    def polling(
        self, module: TargetModule, index: int, spec: PollingSpec, accessors: list[Accessor], plans: list[Plan]
    ) -> None:
        """Add a polling helper's result accessors and its plans: its remote cancellation's, then its own.

        The plan names the create, poll, and result operations, the states, the bindings, the interval, and the
        immediate result, each only when the helper declares it.
        """
        helper = spec.helper
        tree, name = helper.tree, helper.name
        result, poll = self.result(module, spec), _response_type(module, spec.poll)
        create = _response_type(module, spec.operation)
        entries = [
            ("helper_id", stable_repr(name)),
            *self.linked(module, spec.operation, ("operation", "create")),
            ("accepted", stable_repr(tuple(tree["accepted_statuses"]))),
            *self.linked(module, spec.poll, ("poll_operation", "poll")),
            ("state", self.selector(module, tree["state"])),
            *((state, stable_repr(tuple(map(_wire, values)))) for state in STATES if (values := tree[state])),
        ]
        if bindings := tree["bindings"]:
            entries.append(("bindings", self.bindings(module, bindings)))
        if spec.result == "inline":
            what = f"the result of {name} in its final poll"
            accessors.append(
                self.accessor(module, numbered("_result", index), poll, module.optional(result), what, spec.steps)
            )
            entries.extend((
                ("inline", numbered("_result", index)),
                ("inline_selector", self.selector(module, tree["result"]["selector"])),
            ))
        if (fetch := spec.fetch) is not None:
            entries.extend(self.linked(module, fetch, ("fetch_operation", "fetch")))
            if bindings := tree["result"]["bindings"]:
                entries.append(("fetch_bindings", self.bindings(module, bindings)))
        if (steps := spec.immediate) is not None:
            immediate = tree["immediate_result"]
            what = f"the result of {name} in an immediate create response"
            accessors.append(
                self.accessor(module, numbered("_immediate", index), create, module.optional(result), what, steps)
            )
            entries.extend((
                ("immediate", numbered("_immediate", index)),
                ("immediate_statuses", stable_repr(tuple(immediate["statuses"]))),
                ("immediate_selector", self.selector(module, immediate["selector"])),
            ))
        interval = tree["interval"]
        entries.append(("interval", stable_repr(float(interval["seconds"]))))
        if (header := interval["retry_after_header"]) is not None:
            entries.append(("retry_after_header", stable_repr(header)))
        if (cancel := spec.cancel) is not None:
            plans.append(self.cancel(module, index, spec, cancel))
            entries.append(("cancel", numbered("CANCEL", index)))
        if (expires_at := tree.get("expires_at")) is not None:
            entries.append(("expires_at", self.selector(module, expires_at)))
        plan = module.local(_POLLING, "PollingPlan")
        annotation = subscript_text(module.name("typing", "Final"), (subscript_text(plan, (result, poll, create)),))
        plans.append(Plan(numbered("PLAN", index), annotation, plan, _arguments(entries)))

    def cancel(self, module: TargetModule, index: int, spec: PollingSpec, cancel: OperationSpec) -> Plan:
        """Return the plan of a polling helper's remote cancellation, typed by its operation's response."""
        bindings = spec.helper.tree["remote_cancel"]["bindings"]
        entries = list(self.linked(module, cancel))
        if bindings:
            entries.append(("bindings", self.bindings(module, bindings)))
        plan = module.local(_POLLING, "CancelPlan")
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(plan, (_response_type(module, cancel),)),)
        )
        return Plan(numbered("CANCEL", index), annotation, plan, _arguments(entries))

    def module(self, *, asynchronous: bool) -> Templated:  # noqa: PLR0914
        """Return the sync or asyncio module of the helper namespaces and the helpers."""
        prefix = class_prefix(asynchronous=asynchronous)
        root = f"{prefix}ProtocolHelpers"
        nodes: dict[tuple[str, ...], dict[str, tuple[str, str]]] = {(): {}}
        named: dict[str, str] = {}
        kinds: dict[str, str] = {}
        for spec in (*self.helpers, *self.streams, *self.sockets):
            helper = spec.helper
            for parts, class_name in helper_classes(helper.name, helper.kind, self.python_version):
                nodes.setdefault(parts[:-1], {})[parts[-1]] = (f"{prefix}{class_name}", ".".join(parts))
                if parts == tuple(helper.name.split(".")):
                    named[helper.name] = f"{prefix}{class_name}"
                    kinds[f"{prefix}{class_name}"] = _helper_noun(helper.kind)
                else:
                    nodes.setdefault(parts, {})
        leaves = {named[spec.helper.name]: spec for spec in self.helpers}
        streams = {named[spec.helper.name]: spec for spec in self.streams}
        sockets = {named[spec.helper.name]: spec for spec in self.sockets}
        handles = {
            name: _handle(spec, prefix, self.python_version)
            for name, spec in leaves.items()
            if isinstance(spec, PollingSpec) and spec.cancel is not None
        }
        names = {
            root,
            *(name for children in nodes.values() for name, _ in children.values()),
            *handles.values(),
        }
        module = TargetModule(self.resources.types, names, level=2)
        core = module.local("_runtime.protocols.client", f"{prefix}ClientCore")
        base_core = module.local("_runtime.client.client", f"{prefix}ClientCore")
        cached = module.name("functools", "cached_property")
        namespaces = [
            Namespace(
                f"{prefix}{namespace_class(parts, self.python_version)}" if parts else root,
                f"The {'.'.join(parts)} protocol helpers." if parts else "The protocol helpers of this API.",
                core if parts else base_core,
                "" if parts else core,
                tuple(
                    Child(attribute, child, f"The {dotted} {kinds.get(child, 'protocol helpers')}.")
                    for attribute, (child, dotted) in children.items()
                ),
            )
            for parts, children in nodes.items()
        ]
        helpers = [
            self.leaf(module, index, name, spec, handle=handles.get(name), asynchronous=asynchronous)
            for group in (leaves, streams, sockets)
            for index, (name, spec) in enumerate(group.items())
        ]
        return templated(
            "helpers.jinja2",
            helpers_template.render_with_scope,
            asynchronous=asynchronous,
            docstring=f"The {_mode_word(asynchronous=asynchronous)} protocol helpers of this package, by their "
            "dotted names.",
            imports=module.imports(),
            core=core,
            cached_property=cached,
            namespaces=namespaces,
            helpers=helpers,
        )

    @staticmethod
    def what(spec: PaginationSpec | PollingSpec | CacheSpec | UploadSpec | StreamSpec | SocketSpec) -> str:
        """Return the docstring of a helper's class: its name, kind, and its operation's route."""
        return f"The {spec.helper.name} {_helper_noun(spec.helper.kind)} of {_route(spec.operation)}."

    def leaf(
        self,
        module: TargetModule,
        index: int,
        name: str,
        spec: PaginationSpec | PollingSpec | CacheSpec | UploadSpec | StreamSpec | SocketSpec,
        *,
        handle: str | None,
        asynchronous: bool,
    ) -> HelperClass:
        """Return a helper's class, with a polling helper's handle class when it cancels remotely.

        `index` is the helper's position among the stream helpers, the WebSocket helpers, or the other helpers.
        """
        what, own = self.what(spec), None
        if isinstance(spec, PollingSpec):
            methods = self.start(module, index, spec, handle, asynchronous=asynchronous)
            own = None if handle is None else self.handle(module, index, spec, handle, asynchronous=asynchronous)
        elif isinstance(spec, UploadSpec):
            methods = self.upload_methods(module, index, spec, asynchronous=asynchronous)
        elif isinstance(spec, CacheSpec):
            methods = [self.fetch(module, index, spec, asynchronous=asynchronous)]
        elif isinstance(spec, StreamSpec):
            methods = self.stream_methods(module, index, spec, asynchronous=asynchronous)
        elif isinstance(spec, SocketSpec):
            methods = [self.socket_method(module, index, spec, asynchronous=asynchronous)]
        else:
            methods = self.methods(module, index, spec, asynchronous=asynchronous)
        return HelperClass(name, what, tuple(methods), own)

    def methods(self, module: TargetModule, index: int, spec: PaginationSpec, *, asynchronous: bool) -> list[Function]:
        """Return a pagination helper's page, iterate, next_page, and resume methods."""
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous)
        runtime = "_runtime.protocols.pagination"
        item, page = module.hint(spec.item), _response_type(module, spec.operation)
        page_type = subscript_text(module.local(runtime, "Page"), (item, page))
        pager = subscript_text(module.local(runtime, twin_name("Pager", asynchronous=asynchronous)), (item, page))
        plan = _helper_plan(module, "PLAN", index)
        first, iterate, following, resume = (
            module.local(runtime, twin_name(name, asynchronous=asynchronous)) for name in _PAGE_CALLS
        )
        state = _checkpoint(module)
        return [
            shape.function(
                plan, "page", (), page_type, f"Fetch the first page of {shape.route}.", first, coroutine=asynchronous
            ),
            shape.function(
                plan,
                "iterate",
                (),
                pager,
                f"Return a pager over the items of {shape.route}; it sends nothing until it is iterated.",
                iterate,
            ),
            shape.function(
                plan,
                "next_page",
                (Parameter("page", page_type),),
                module.optional(page_type),
                "Fetch the page after a page of this helper, or return None after the last page.",
                following,
                sent=False,
                coroutine=asynchronous,
            ),
            shape.function(
                plan,
                "resume",
                (state,),
                pager,
                "Return a pager continuing a checkpoint; it sends nothing until it is iterated.",
                resume,
            ),
        ]

    def start(
        self, module: TargetModule, index: int, spec: PollingSpec, handle: str | None, *, asynchronous: bool
    ) -> list[Function]:
        """Return a polling helper's start and resume methods, which return its handle, or its own handle class.

        The resume method is never a coroutine.
        """
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous)
        base = module.local(_POLLING, twin_name("LroHandle", asynchronous=asynchronous))
        returns = handle or subscript_text(base, (self.result(module, spec), _response_type(module, spec.poll)))
        plan = _helper_plan(module, "PLAN", index)
        extra = (("handle", handle),) if handle is not None else ()
        start = module.local(_POLLING, twin_name("start_operation", asynchronous=asynchronous))
        resume = module.local(_POLLING, twin_name("resume_operation", asynchronous=asynchronous))
        state = _checkpoint(module)
        return [
            shape.function(
                plan,
                "start",
                (),
                returns,
                f"Create the operation of {shape.route} and return the handle that polls it.",
                start,
                extra=extra,
                coroutine=asynchronous,
            ),
            shape.function(
                plan,
                "resume",
                (state,),
                returns,
                "Return a handle continuing a checkpoint of this helper; it sends nothing until it polls.",
                resume,
                sent=False,
                extra=extra,
            ),
        ]

    def fetch(self, module: TargetModule, index: int, spec: CacheSpec, *, asynchronous: bool) -> Function:
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous, body=False)
        plan = _helper_plan(module, "PLAN", index)
        result = subscript_text(
            module.local("_runtime.protocols.caches", "CacheResult"), (_response_type(module, spec.operation),)
        )
        fetch = module.local(_CACHE, twin_name("fetch", asynchronous=asynchronous))
        docstring = f"Fetch {shape.route} through the helper's cache, revalidating a stale entry."
        return shape.function(plan, "fetch", (), result, docstring, fetch, coroutine=asynchronous)

    def handle(self, module: TargetModule, index: int, spec: PollingSpec, name: str, *, asynchronous: bool) -> Handle:
        """Return a polling helper's own handle class, which also cancels its operation remotely."""
        cancel = spec.cancel
        assert cancel is not None
        base = module.local(_POLLING, twin_name("LroHandle", asynchronous=asynchronous))
        receipt = subscript_text(
            module.local("_runtime.protocols.records", "CancelReceipt"), (_response_type(module, cancel),)
        )
        route = _route(cancel)
        return Handle(
            name,
            subscript_text(base, (self.result(module, spec), _response_type(module, spec.poll))),
            f"A handle of the {spec.helper.name} polling helper, which also cancels the operation with {route}.",
            receipt,
            _helper_plan(module, "CANCEL", index),
        )

    def upload(self, module: TargetModule, index: int, spec: UploadSpec) -> Plan:
        """Return an upload helper's plan: its operations, selectors, targets, bindings, and completion.

        Each optional entry appears only when the helper declares it.
        """
        helper = spec.helper
        tree, name = helper.tree, helper.name
        create, probe, append = tree["create"], tree["probe"], tree["append"]
        entries = [
            ("helper_id", stable_repr(name)),
            *self.linked(module, spec.operation, ("operation", "create")),
            *self.linked(module, spec.probe, ("probe_operation", "probe")),
            ("remote_offset", self.selector(module, probe["remote_offset"])),
            *self.linked(module, spec.append, ("append_operation", "append")),
            ("offset", self.target(module, append["offset"])),
            ("partial_commit", stable_repr(tree["partial_commit"] == "allowed")),
        ]
        if (size := create.get("size")) is not None:
            entries.append(("size", self.target(module, size)))
        if (expires_at := create.get("expires_at")) is not None:
            entries.append(("expires_at", self.selector(module, expires_at)))
        entries.extend(
            (key, self.bindings(module, bindings))
            for key, bindings in (("probe_bindings", probe["bindings"]), ("append_bindings", append["bindings"]))
            if bindings
        )
        if (length := append.get("length")) is not None:
            entries.append(("length", self.target(module, length)))
        if (checksum := append.get("checksum")) is not None:
            entries.extend((
                ("checksum", self.target(module, checksum["target"])),
                ("checksum_algorithm", stable_repr(checksum["algorithm"])),
                ("checksum_encoding", stable_repr(checksum["encoding"])),
                ("checksum_prefix", stable_repr(checksum["algorithm_prefix"])),
            ))
        if (completion := spec.completion) is not None:
            entries.extend((
                *self.linked(module, completion, ("completion_operation", "completion")),
                *(
                    ("completion_bindings", self.bindings(module, bindings))
                    for bindings in (tree["completion"]["bindings"],)
                    if bindings
                ),
            ))
        plan = module.local(_UPLOADS, "UploadPlan")
        result = _result_type(module, spec.completion)
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(plan, (result, _response_type(module, spec.operation))),)
        )
        return Plan(numbered("PLAN", index), annotation, plan, _arguments(entries))

    def upload_methods(
        self, module: TargetModule, index: int, spec: UploadSpec, *, asynchronous: bool
    ) -> list[Function]:
        """Return an upload helper's start and resume methods, which return the handle that appends its chunks."""
        size = None if spec.size is None else spec.size.python_name
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous, skip=size)
        prefix = class_prefix(asynchronous=asynchronous)
        handle = subscript_text(
            module.local(_UPLOADS, f"{prefix}UploadHandle"), (_result_type(module, spec.completion),)
        )
        source = Parameter("source", module.name(".", "UploadSource"))
        state = _checkpoint(module)
        plan = _helper_plan(module, "PLAN", index)
        start = module.local(_UPLOADS, twin_name("start_upload", asynchronous=asynchronous))
        resume = module.local(_UPLOADS, twin_name("resume_upload", asynchronous=asynchronous))
        return [
            shape.function(
                plan,
                "start",
                (source,),
                handle,
                f"Measure the source, create the upload of {shape.route}, and return its handle.",
                start,
                coroutine=asynchronous,
            ),
            shape.function(
                plan,
                "resume",
                (source, state),
                handle,
                "Check a checkpoint and the source size, then continue from the server offset.",
                resume,
                sent=False,
                coroutine=asynchronous,
            ),
        ]

    @staticmethod
    def event_type(module: TargetModule, spec: StreamSpec) -> str:
        """Return the type of a stream's event data: its event types, with UnknownEvent when it keeps unknown events.

        A stream without event schemas gives each event's data as text.
        """
        if not spec.events:
            return "str"
        types = [use.type for _, use in spec.events if use.type is not None]
        unknown = (module.local("_runtime.protocols.streams", "UnknownEvent"),) if spec.keeps_unknown else ()
        return module.union(_merged(module, types), *unknown)

    def stream_plan(self, module: TargetModule, index: int, spec: StreamSpec) -> Plan:
        """Return a stream helper's plan: its identity, operation, media type, event and error decoders, and end.

        An NDJSON plan also names its kind, and its final line when the body may end without a line end, a plan of
        a helper declaring resumption how it reopens its stream, and that of an itemSchema event stream its fields.
        A plan without event schemas gives each event's data as its text.
        """
        helper, codec = spec.helper, self.resources.codec
        tree = helper.tree
        plan = module.local(_STREAMS, "EventPlan")
        entries = [
            ("helper_id", stable_repr(helper.name)),
            *self.linked(module, spec.operation),
            ("media", stable_repr(spec.media)),
        ]
        if not spec.events:
            entries.append(("text", "str"))
        elif (selector := discriminator(helper)) is None:
            entries.append(("event", codec(module, spec.events[0][1])))
        else:
            entries.append((
                "routes",
                tuple_display(tuple_display((stable_repr(key), codec(module, use))) for key, use in spec.events),
            ))
            if selector["from"] == "body":
                entries.append(("discriminator", self.selector(module, selector)))
            if spec.keeps_unknown:
                entries.append(("unknown", module.local(_STREAMS, "unknown_event")))
        if spec.errors:
            entries.append((
                "errors",
                tuple_display(tuple_display((stable_repr(key), codec(module, use))) for key, use in spec.errors),
            ))
        if (completion := tree["completion"])["kind"] != "eof":
            entries.extend((
                ("completion", stable_repr(completion["kind"])),
                ("terminal", stable_repr(completion["value"])),
            ))
        if helper.kind != "sse":
            entries.append(("kind", stable_repr(helper.kind)))
            if (final := tree["final_line"]) != "require_newline":
                entries.append(("final_line", stable_repr(final)))
        if (reopen := spec.reopen) is not None:
            entries.append(("resume", self.resumption(module, spec, reopen)))
        if spec.fields:
            entries.append(("fields", "True"))
        annotation = subscript_text(
            module.name("typing", "Final"), (subscript_text(plan, (self.event_type(module, spec),)),)
        )
        return Plan(numbered("STREAM", index), annotation, plan, _arguments(entries))

    def resumption(self, module: TargetModule, spec: StreamSpec, reopen: OperationSpec) -> str:
        """Return the runtime record of a stream helper's resumption: its reopen, cursor, bindings, and expiry.

        A setting is named only when it differs from the runtime's default.
        """
        resume = spec.helper.tree["resume"]
        entries = [
            *self.linked(module, reopen),
            ("media", stable_repr(spec.reopen_media)),
            ("write", self.target(module, resume["write"])),
        ]
        if spec.own:
            entries.append(("own", "True"))
        if (cursor := resume["cursor"]) != "event_id":
            entries.append(("cursor", self.selector(module, cursor)))
            entries.extend(
                (name, stable_repr(resume[name]))
                for name, default in (("missing", "inherit"), ("null", "clear"))
                if resume[name] != default
            )
        if bindings := resume["bindings"]:
            entries.append(("bindings", self.bindings(module, bindings)))
        if (reasons := tuple(resume["reconnect_on"])) != ("transport_interruption",):
            entries.append(("reconnect_on", stable_repr(reasons)))
        if (expires_at := resume.get("expires_at")) is not None:
            entries.append(("expires_at", self.selector(module, expires_at)))
        return _call(module.local(_STREAMS, "StreamResumePlan"), entries)

    def stream_methods(
        self, module: TargetModule, index: int, spec: StreamSpec, *, asynchronous: bool
    ) -> list[Function]:
        """Return a stream helper's open method, taking its operation's parameters and body, and any resume method.

        The resume method takes a checkpoint and the open method's options; a reopen of the helper's own operation also
        takes the open method's arguments and body, which it sends again.
        """
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous)
        handle = module.local(_STREAMS, twin_name("EventStream", asynchronous=asynchronous))
        plan = _helper_plan(module, "STREAM", index)
        opener = module.local(_STREAMS, twin_name("open_events", asynchronous=asynchronous))
        stream = _STREAM_KINDS[spec.helper.kind]
        returns = subscript_text(handle, (self.event_type(module, spec),))
        methods = [
            shape.function(
                plan,
                "open",
                (),
                returns,
                f"Open the {stream} of {shape.route}, returning once its response is a declared success.",
                opener,
                coroutine=asynchronous,
            )
        ]
        if spec.reopen is not None:
            resume = module.local(_STREAMS, twin_name("resume_events", asynchronous=asynchronous))
            methods.append(
                shape.function(
                    plan,
                    "resume",
                    (_checkpoint(module),),
                    returns,
                    f"Reopen the {stream} after a checkpoint's cursor, returning once its response is a declared "
                    "success.",
                    resume,
                    sent=spec.own,
                    coroutine=asynchronous,
                )
            )
        return methods

    def message_types(self, module: TargetModule, spec: SocketSpec) -> tuple[str, str]:
        """Return the types a WebSocket helper sends and receives: a schema's types, str for text, bytes for bytes."""
        return self.message_type(module, spec.sends), self.message_type(module, spec.receives)

    def message_type(self, module: TargetModule, routes: tuple[MessageRoute, ...]) -> str:
        """Return the type of a WebSocket direction's messages, `Never` where an AsyncAPI channel carries none.

        The type of several messages is the union of theirs, each member once.
        """
        if not routes:
            return module.name("typing", "Never")
        if len(routes) == 1:
            return self.resources.surface(module, MESSAGE_CODECS[routes[0].codec].media, routes[0].use)
        spelled: list[str] = []
        for route in routes:
            if route.use is None or (value := route.use.type) is None:
                spelled.append(self.resources.surface(module, MESSAGE_CODECS[route.codec].media, route.use))
            else:
                spelled.extend(map(module.hint, value.members if isinstance(value, UnionType) else (value,)))
        return module.union(*spelled)

    def socket_plan(self, module: TargetModule, index: int, spec: SocketSpec) -> Plan:
        """Return a WebSocket helper's plan: its identity, handshake call, messages, and subprotocols.

        Only the settings that differ from the plan's defaults are written.
        """
        helper = spec.helper
        tree = helper.tree
        plan = module.local("_runtime.protocols.websocket", "ChannelPlan")
        entries = [
            ("helper_id", stable_repr(helper.name)),
            *self.linked(module, spec.operation),
            ("fingerprint", stable_repr(self.fingerprints[helper.name])),
        ]
        several = []
        for direction, routes in (("send", spec.sends), ("receive", spec.receives)):
            model = "encoder" if direction == "send" else "decoder"
            if len(routes) > 1:
                several.append((
                    f"{direction}_routes",
                    tuple_display(self.route(module, route, model) for route in routes),
                ))
                continue
            codec, frame, use = (routes[0].codec, routes[0].frame, routes[0].use) if routes else ("none", "text", None)
            if codec != "json":
                entries.append((f"{direction}_codec", stable_repr(codec)))
            if frame != "text":
                entries.append((f"{direction}_frame", stable_repr(frame)))
            if use is not None:
                entries.append((model, self.resources.codec(module, use)))
        if subprotocols := tree["subprotocols"]:
            entries.append(("subprotocols", stable_repr(tuple(subprotocols))))
        entries.extend(several)
        if (pointer := spec.discriminator) is not None:
            entries.append(("discriminator", self.selector(module, {"from": "body", "pointer": pointer})))
        sent, received = self.message_types(module, spec)
        annotation = subscript_text(module.name("typing", "Final"), (subscript_text(plan, (sent, received)),))
        return Plan(numbered("SOCKET", index), annotation, plan, _arguments(entries))

    def route(self, module: TargetModule, route: MessageRoute, model: str) -> str:
        """Return the runtime record of one message of a direction that carries several, naming only what differs."""
        entries = [
            (name, stable_repr(value))
            for name, value, default in (("frame", route.frame, "text"), ("codec", route.codec, "json"))
            if value != default
        ]
        if route.use is not None:
            entries.append((model, self.resources.codec(module, route.use)))
        entries.extend(
            (name, stable_repr(value)) for name, value in (("tag", route.tag), ("key", route.key)) if value is not None
        )
        if route.type is not None:
            entries.append(("type", module.hint(route.type)))
        return _call(module.local("_runtime.protocols.websocket", "MessageRoute"), entries)

    def socket_method(self, module: TargetModule, index: int, spec: SocketSpec, *, asynchronous: bool) -> Function:
        """Return a WebSocket helper's connect method, which takes its operation's parameters and is never awaited."""
        options = _helper_options(spec.helper.kind)
        shape = self.resources.call_shape(module, spec.operation, options, asynchronous=asynchronous, body=False)
        runtime = "_runtime.protocols.websocket"
        session = module.local(runtime, twin_name("WebSocketSession", asynchronous=asynchronous))
        plan = _helper_plan(module, "SOCKET", index)
        opener = module.local(runtime, twin_name("connect_socket", asynchronous=asynchronous))
        sent, received = self.message_types(module, spec)
        returns = subscript_text(session, (sent, received))
        summary = f"Open the WebSocket of {shape.route}, returning once its handshake got a valid 101."
        if asynchronous:
            returns = subscript_text(module.name("contextlib", "AbstractAsyncContextManager"), (returns,))
            summary = f"Open the WebSocket of {shape.route} for an async with block once its handshake got a valid 101."
        return shape.function(plan, "connect", (), returns, summary, opener)


class ClientRenderer:
    """Render every module of one client package from its plan, codec plan, and wire plan."""

    def __init__(
        self,
        *,
        config: ClientGenerationConfig,
        plan: ClientPlan,
        batch: GeneratedTypeContractBatch,
        wire: WirePlan,
        codecs: ClientCodecs,
        helpers: tuple[PaginationSpec | PollingSpec | CacheSpec | UploadSpec, ...] = (),
        streams: tuple[StreamSpec, ...] = (),
        sockets: tuple[SocketSpec, ...] = (),
        fingerprints: Mapping[str, str] | None = None,
        webhooks: Callable[[Mapping[TypeUseId, UseAccessors]], tuple[tuple[PurePosixPath, Templated], ...]],
        signatures: frozenset[str] = frozenset(),
        backend: CodecBackend,
        types: TypeNames,
        dependencies: tuple[str, ...] = (),
        templates: TemplateOverlay | None = None,
        use_schema_description: bool = False,
        use_single_line_docstring: bool = False,
        tools: tuple[ToolSpec, ...] | None = None,
        untrusted_input: bool = False,
    ) -> None:
        """Keep the plans and helpers; the model bindings module and its accessors are rendered when first used.

        The webhook modules are rendered from the use accessors; `signatures` holds the webhook signature kinds. The
        README names the model backend and the runtime dependencies, and a template directory overrides builtin roles.
        Operation methods are documented by the models' docstring options, and `tools` are those of a package with a
        tool table, whose JSON schemas leave the models' descriptions, titles, and examples out for `untrusted_input`.
        """
        self.config = config
        self.plan = plan
        self.batch = batch
        self.channels = batch.channels is not None
        self.wire = wire
        self.codecs = codecs
        self.helpers = helpers
        self.streams = streams
        self.sockets = sockets
        self.fingerprints = fingerprints or {}
        self.webhooks = webhooks
        self.signatures = signatures
        self.backend = backend
        self.types = types
        self.dependencies = dependencies
        self.role: Role = roles(templates)
        self.use_schema_description = use_schema_description
        self.use_single_line_docstring = use_single_line_docstring
        self.tools = tools
        self.untrusted_input = untrusted_input

    @cached_property
    def bindings(self) -> RenderedBindings:
        """Return the model bindings module of every bound use, rendered once."""
        return render_model_bindings(self.codecs, self.types)

    @cached_property
    def accessors(self) -> dict[TypeUseId, UseAccessors]:
        """Return the codec accessors of every bound use."""
        return {item.use: item for item in self.bindings.uses}

    def file(self, path: PurePosixPath, kind: str, module: Templated) -> RenderedFile:
        """Return one generated file of the package, rendered through its role."""
        return RenderedFile(path=path, kind=kind, text=module.render(self.role))

    def readme(
        self, capabilities: Capabilities, runtime: tuple[PurePosixPath, ...], resources: _Resources, *, bodies: bool
    ) -> Templated:
        """Describe the finalized package: how to call it, its operations, dependencies, and generation details.

        The runtime holds the paths of the copied runtime modules, and `bodies` marks a package with a bodies module.
        """
        config = self.config
        helpers = (*self.helpers, *self.streams, *self.sockets)
        groups: dict[str, list[str]] = {}
        for path in runtime:
            groups.setdefault(path.parent.as_posix(), []).append(path.name)
        public = ("options", *(("bodies",) if bodies else ()), "errors")
        summaries = list(resources.summaries())
        return templated(
            "readme.jinja2",
            readme_template.render_with_scope,
            package=config.package,
            retry_statuses=english_list(_RETRY_STATUSES, "and", "serial"),
            public_modules=english_list((*public, "response types"), "and", "serial"),
            reference="_generated_docs/runtime.md",
            example=self.example([keywords for _, keywords in summaries], resources) if self.plan.operations else None,
            credentials=[CredentialLabel(item.name, _KIND_LABELS[item.scheme.kind]) for item in self.plan.credentials],
            signature_style=config.signature_style,
            body_arguments=config.body_arguments,
            backend=self.backend,
            model_package=config.model_package,
            operations=[summary for summary, _ in summaries],
            contracts=json.dumps([_contract(spec) for spec in self.plan.operations], indent=2, ensure_ascii=True),
            helpers=json.dumps([_helper(spec) for spec in helpers], indent=2, ensure_ascii=True) if helpers else "",
            stream_label=self.stream_label if self.streams else "",
            resumes=any(spec.reopen is not None for spec in self.streams),
            sockets=bool(self.sockets),
            channels=self.channels,
            stream_channels=self.channels and bool(self.streams),
            perspective=config.asyncapi_perspective,
            kinds=sorted({spec.helper.kind for spec in self.helpers}),
            compression=json.dumps(accepted, indent=2, ensure_ascii=True)
            if (accepted := self._accepted_encodings())
            else "",
            dependencies=self.dependencies,
            security=sorted(capabilities.security),
            capabilities=sorted(capabilities.helpers),
            runtime=[{"package": package, "modules": modules} for package, modules in groups.items()],
            tools=self.tools is not None,
            mcp=self.config.tools == "mcp",
            tool_example=next((tool.name for tool in self.tools or ()), "..."),
            tool_listing=json.dumps(
                [{"tool": tool.name, **_named(tool.operation, "operation")} for tool in self.tools or ()],
                indent=2,
                ensure_ascii=True,
            ),
        )

    def example(self, keywords: Sequence[tuple[str, ...]], resources: _Resources) -> dict[str, object]:
        """Return the README's use of an operation: the client's arguments, the statements, and what they assume.

        The client sends to the operation's default server with the credentials of its first security alternative.
        `keywords` holds the keywords each operation requires, in operation order, `...` standing for each value
        without a literal; `calls` holds the synchronous statements and `awaited` the asynchronous ones.
        """
        index, helper = self.example_operation()
        spec = self.plan.operations[index]
        server = spec.servers[0].default_url
        names = {item.scheme.name: item.name for item in self.plan.credentials}
        alternative = spec.security.alternatives[0] if spec.security is not None and spec.security.alternatives else ()
        secured = [
            keyword_argument(names[item.scheme.name], _CREDENTIAL_VALUES[item.scheme.kind]) for item in alternative
        ]
        arguments = ", ".join((f"base_url={json.dumps(server)}", *secured))
        if helper is None:
            invocation = call_text(f"client.{spec.resource}.{spec.name}", keywords[index])
            calls, awaited = [f"result = {invocation}"], [f"result = await {invocation}"]
        else:
            name, stream = helper
            calls, awaited = _opened(
                name, resources.helper_keywords(spec, body=stream), stream=stream, channel=self.channels
            )
        return {
            "operation": _named(spec, "operation")["operation"],
            "server": server,
            "arguments": arguments,
            "calls": calls,
            "awaited": awaited,
            "helper": None if helper is None else helper[0],
            "secured": bool(secured),
            "placeholders": "..." in arguments + calls[0],
        }

    def example_operation(self) -> tuple[int, tuple[str, bool] | None]:
        """Return the position of the operation the README uses, and the helper it uses it through, if any.

        The operation is the first that is neither the handshake of a WebSocket helper nor one whose success bodies are
        all event streams or NDJSON. Without one, it is the first operation that has a WebSocket or stream helper,
        used through its first helper, named with whether it is a stream helper; or else the first of all.
        """
        sockets = {item.operation.index for item in self.sockets}
        operations = self.plan.operations
        plain = (index for index, spec in enumerate(operations) if spec.index not in sockets and not stream_only(spec))
        if (index := next(plain, None)) is not None:
            return index, None
        opened: dict[int, tuple[str, bool]] = {}
        for item in self.sockets:
            opened.setdefault(item.operation.index, (item.helper.name, False))
        for item in self.streams:
            opened.setdefault(item.operation.index, (item.helper.name, True))
        index = next((index for index, spec in enumerate(operations) if spec.index in opened), 0)
        return index, opened.get(operations[index].index)

    def _accepted_encodings(self) -> dict[str, list[str]]:
        """Return the request codings each operation accepts, by its resource and method name."""
        return {
            f"{spec.resource}.{spec.name}": list(spec.accepted_content_encodings)
            for spec in self.plan.operations
            if spec.accepted_content_encodings
        }

    def runtime_documentation(self, capabilities: Capabilities) -> Templated:
        """Render the runtime settings and obligations of the capabilities the package declares."""
        credentials = self.plan.credentials
        example = None
        if credentials:
            value, annotation = _CREDENTIAL_EXAMPLES[credentials[0].scheme.kind]
            example = CredentialExample(credentials[0].name, value, annotation)
        pages = _pages(self.helpers)
        kinds = {spec.continuation["kind"] for spec in pages}
        return templated(
            "runtime.jinja2",
            runtime_template.render_with_scope,
            package=self.config.package,
            defaults=_RUNTIME_DEFAULTS,
            oauth=capabilities.oauth,
            schemes=capabilities.schemes,
            security=bool(capabilities.security),
            raw_bytes=capabilities.raw_body == "bytes",
            multipart_requests=capabilities.multipart_requests,
            credentials=[CredentialLabel(item.name, _KIND_LABELS[item.scheme.kind]) for item in credentials],
            example=example,
            flows=any(item.flows for item in credentials),
            pagination=RuntimePagination(
                "cursor" in kinds, not kinds.isdisjoint(COUNTED_CONTINUATIONS), _follows(self.helpers)
            )
            if pages
            else None,
            polling=any(isinstance(spec, PollingSpec) for spec in self.helpers),
            limits=_HELPER_LIMITS,
            cache=_caches(self.helpers),
            uploads=any(isinstance(spec, UploadSpec) for spec in self.helpers),
            streams=RuntimeStreams(
                self.stream_label,
                any(spec.helper.kind == "ndjson" for spec in self.streams),
                any(spec.reopen is not None for spec in self.streams),
                any(
                    _no_content(operation)
                    for spec in self.streams
                    for operation in (spec.operation, spec.reopen)
                    if operation is not None
                ),
            )
            if self.streams
            else None,
            sockets=bool(self.sockets),
            compression=bool(self._accepted_encodings()),
        )

    @cached_property
    def stream_label(self) -> str:
        """Return the kinds of the package's stream helpers, as their documentation names them."""
        return english_list(dict.fromkeys(HELPER_KINDS[spec.helper.kind].label for spec in self.streams), "or", "each")

    def helper_files(self, resources: _Resources) -> tuple[RenderedFile, ...]:
        """Return the modules of the package's protocol helpers, none without helpers."""
        if not (self.helpers or self.streams or self.sockets):
            return ()
        assert self.batch.names is not None
        helpers = _Helpers(resources, self.fingerprints, self.batch.names.python_version)
        return (
            self.file(PurePosixPath("protocols", "_plans.py"), "protocols", helpers.plans()),
            self.file(PurePosixPath("protocols", "_helpers.py"), "protocols", helpers.module(asynchronous=False)),
            self.file(PurePosixPath("protocols", "_async_helpers.py"), "protocols", helpers.module(asynchronous=True)),
        )

    def public_files(self, facades: _Facades, resources: _Resources) -> Iterator[RenderedFile]:
        """Yield the package initializer, the clients, and the public modules the package declares."""
        yield self.file(PurePosixPath("__init__.py"), "package", facades.package())
        yield self.file(PurePosixPath("_client.py"), "client", resources.client(asynchronous=False))
        yield self.file(PurePosixPath("_async_client.py"), "client", resources.client(asynchronous=True))
        yield self.file(PurePosixPath("options.py"), "options", facades.options())
        yield self.file(PurePosixPath("errors.py"), "errors", facades.errors())
        yield self.file(PurePosixPath("responses.py"), "responses", facades.responses())
        if (auth := facades.auth(self.plan.credentials)) is not None:
            yield self.file(PurePosixPath("auth.py"), "auth", auth)
        if (bodies := facades.bodies()) is not None:
            yield self.file(PurePosixPath("bodies.py"), "bodies", bodies)
        if (protocols := facades.protocols()) is not None:
            yield self.file(PurePosixPath("protocols", "__init__.py"), "protocols", protocols)
        if self.tools is not None:
            yield self.file(
                PurePosixPath("tools.py"),
                "tools",
                facades.tools(
                    prose=not self.untrusted_input,
                    rejected=rejected_patterns(self.batch.fields) if self.config.tools == "mcp" else frozenset(),
                ),
            )
        if self.config.tools == "mcp":
            yield self.file(PurePosixPath("mcp_server.py"), "mcp_server", facades.mcp_server(self.config.package))
        resources_docstring = facade_module("resources", "The resources of the clients.")
        yield self.file(PurePosixPath("resources", "__init__.py"), "package", resources_docstring)

    def resource_files(self, facades: _Facades, resources: _Resources) -> Iterator[RenderedFile]:
        """Yield each resource's package and modules, then the types packages and modules of the resources."""
        for resource in self.plan.resources:
            directory = PurePosixPath("resources", *resource.parts)
            yield self.file(directory / "__init__.py", "package", facades.resource_package(resource))
            yield self.file(directory / "_sync.py", "resource", resources.resource(resource, asynchronous=False))
            yield self.file(directory / "_async.py", "resource", resources.resource(resource, asynchronous=True))
        yield self.file(PurePosixPath("types", "__init__.py"), "package", facades.types())
        types = _Types(self.plan, self.accessors, types=self.types)
        for resource in self.plan.resources:
            directory = PurePosixPath("types", *resource.parts)
            yield self.file(directory / "__init__.py", "package", facades.types_package(resource))
            yield self.file(directory / "_operations.py", "types", types.module(resource))

    def files(self) -> tuple[RenderedFile, ...]:
        """Return every rendered client file in the fixed artifact order."""
        config = self.config
        operations = self.plan.operations
        sent = [media for spec in operations if spec.body is not None for media in spec.body.media]
        received = [media for spec in operations for response in spec.responses for media in response.media]
        capabilities = Capabilities(
            security=declared_security(self.plan),
            helpers=declared_helpers(
                (
                    *(spec.helper.kind for spec in (*self.helpers, *self.streams, *self.sockets)),
                    *(("webhook",) if self.signatures else ()),
                ),
                self.plan,
            ),
            signatures=self.signatures,
            backends=declared_backends(self.codecs, tools=self.tools is not None),
            keywords=config.signature_style == "unpack",
            schemes=bool(self.plan.security_schemes) or any(spec.security is not None for spec in operations),
            binary_bodies=any(media.kind == "binary" for media in sent),
            multipart_requests=any(media.kind == "multipart" for media in sent),
            form_data=any(
                media.kind == "form" and (media.use is None or media.use.type is None) for media in (*sent, *received)
            ),
            response_headers=any(response.headers for spec in operations for response in spec.responses),
            multipart_responses=any(media.kind == "multipart" for media in received),
            extras=self.codecs.extras,
            tools=self.tools is not None,
            mcp=self.config.tools == "mcp",
        )
        assert self.batch.names is not None
        resources = _Resources(
            self.plan,
            self.accessors,
            unpacked=config.signature_style == "unpack",
            helpers=self.helpers,
            streams=self.streams,
            sockets=self.sockets,
            channels=tuple(
                ClientChannel(
                    spec.helper.name,
                    _helper_class(spec.helper.name, spec.helper.kind, self.batch.names.python_version),
                    f"The {_CHANNEL_KINDS[spec.helper.kind]} channel at "
                    f"{escape_docstring(spec.operation.contract.path)}.",
                )
                for spec in sorted((*self.sockets, *self.streams), key=lambda spec: spec.operation.contract.order)
                if self.channels
            ),
            types=self.types,
            raw_body=capabilities.raw_body,
            use_schema_description=self.use_schema_description,
            use_single_line_docstring=self.use_single_line_docstring,
            describe_arguments=self.config.describe_arguments,
        )
        registry = _Registry(self.plan, self.accessors, types=self.types)
        webhooks = tuple(self.file(path, "webhooks", module) for path, module in self.webhooks(self.accessors))
        facades = _Facades(capabilities)
        files = [*self.public_files(facades, resources), *self.resource_files(facades, resources)]
        files.extend((
            self.file(
                PurePosixPath("_generated", "__init__.py"),
                "package",
                facade_module("_generated", "Generated plans of this package."),
            ),
            self.file(PurePosixPath("_generated", "model_bindings.py"), "model_bindings", self.bindings.source),
        ))
        if (records := resources.records) is not None:
            files.append(self.file(PurePosixPath("_generated", "client_arguments.py"), "arguments", records.source()))
        if capabilities.schemes:
            files.append(
                self.file(
                    PurePosixPath("_generated", "security.py"),
                    "security",
                    _Security(self.plan, self.types).source(),
                )
            )
        if self.tools is not None:
            tools = _Tools(resources, self.tools, self.codecs).module()
            files.append(self.file(PurePosixPath("_generated", "tools.py"), "tools", tools))
        files.append(self.file(PurePosixPath("_operations.py"), "operations", registry.module()))
        helpers = (*self.helper_files(resources), *webhooks)
        runtime = tuple(runtime_files(capabilities.modules()))
        readme = self.readme(
            capabilities, tuple(file.path for file in runtime), resources, bodies=bool(facades.body_groups)
        )
        return (
            *files,
            *runtime,
            *helpers,
            self.file(PurePosixPath("README.md"), "readme", readme),
            self.file(
                PurePosixPath("_generated_docs", "runtime.md"),
                "documentation",
                self.runtime_documentation(capabilities),
            ),
        )
