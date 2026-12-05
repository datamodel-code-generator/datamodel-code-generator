"""Render the Python modules of a FastAPI server target from its plan."""

from __future__ import annotations

import keyword
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Final

from datamodel_code_generator._api_generation import RenderedFile, implementation_text, runtime_files
from datamodel_code_generator._api_types import Implementation, NextSteps
from datamodel_code_generator._fastapi._compiled_templates import application as application_template
from datamodel_code_generator._fastapi._compiled_templates import authorize as authorize_template
from datamodel_code_generator._fastapi._compiled_templates import contract as contract_template
from datamodel_code_generator._fastapi._compiled_templates import facade as facade_template
from datamodel_code_generator._fastapi._compiled_templates import implementation as implementation_template
from datamodel_code_generator._fastapi._compiled_templates import main as main_template
from datamodel_code_generator._fastapi._compiled_templates import openapi as openapi_template
from datamodel_code_generator._fastapi._compiled_templates import readme as readme_template
from datamodel_code_generator._fastapi._compiled_templates import router as router_template
from datamodel_code_generator._fastapi._compiled_templates import security as security_template
from datamodel_code_generator._fastapi._compiled_templates import services as services_template
from datamodel_code_generator._fastapi.packages import (
    SERVICES,
    implementations_docstring,
    server_docstring,
    services_package,
)
from datamodel_code_generator._fastapi.plan import (
    Default,
    FilePartSpec,
    JsonPartSpec,
    MemberDefault,
    ParameterDefault,
    RootDefault,
    default_media,
    json_value,
)
from datamodel_code_generator._fastapi.routes import BUILDER_NAMES
from datamodel_code_generator._openapi_codec_plan import EXTRAS
from datamodel_code_generator._python_syntax import (
    call_text,
    dict_display,
    escape_docstring,
    format_docstring,
    keyword_argument,
    list_display,
    set_display,
    subscript_text,
    tuple_display,
)
from datamodel_code_generator._runtime.model_codecs.media import charset, media_kind, range_key
from datamodel_code_generator._target_contract import (
    BuiltinType,
    ConstructorType,
    GenericType,
    ImportedType,
    LiteralScalar,
    LiteralSequence,
    UnionType,
    fact,
)
from datamodel_code_generator._target_contract import label as _label
from datamodel_code_generator._target_module import TargetModule
from datamodel_code_generator._target_naming import NameScope
from datamodel_code_generator._target_operations import SERVER, coded_use, operation_docstring, tags
from datamodel_code_generator._target_render import (
    Keyword,
    Parameter,
    member_plan,
    parameter_plan,
)
from datamodel_code_generator._target_templates import roles, templated
from datamodel_code_generator._target_types import admits_none, styled_without_none
from datamodel_code_generator._target_unicode import casefold
from datamodel_code_generator.model.pydantic_v2.types import annotated_constraint_metadata
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from datamodel_code_generator._fastapi.config import FastAPIConfig
    from datamodel_code_generator._fastapi.plan import (
        Argument,
        BodySpec,
        GroupSpec,
        MediaSpec,
        NativeField,
        OperationSpec,
        ParameterSpec,
        SchemeKind,
        SchemeSpec,
        ServerPlan,
    )
    from datamodel_code_generator._openapi_codec_plan import PydanticBackend
    from datamodel_code_generator._openapi_wire_plan import WirePlan
    from datamodel_code_generator._runtime.model_codecs.parameters import ParameterPlan
    from datamodel_code_generator._target_contract import GeneratedTypeContractBatch, TypeView
    from datamodel_code_generator._target_module import TypeNames
    from datamodel_code_generator._target_templates import Role, Templated, TemplateOverlay

_METADATA: Final = frozenset({"Field", "StringConstraints"})
_SETTINGS: Final = ("dependencies", "operation_dependencies", "prefix")
_ROUTE_TABLES: Final = ("LITERAL_ROUTES", "TEMPLATED_ROUTES")
"""The route tables of a routes module, which the application registers in this order."""
_EXPORTS: Final = (
    ("_generated.contract", "OperationDependencies"),
    ("_runtime.server.application", "validation_error_handler"),
    ("_generated.openapi", "serve_source_openapi"),
)
_PACKAGE_NAMES: Final = (
    "OperationDependencies",
    "build_router",
    "create_app",
    "serve_source_openapi",
    "validation_error_handler",
)
_ROUTERS_DOCSTRING: Final = "Router groups of this package."
_SECURITY_NAMES: Final = ("AsyncAuthorize", "Authorize", "Credentials", "RequirementSets")
_SECURITY_EXPORTS: Final = tuple(("_runtime.server.security", name) for name in _SECURITY_NAMES)
_CREDENTIALS: Final[dict[SchemeKind, str]] = {
    "basic": "HTTP Basic credentials, as `HTTPBasicCredentials`",
    "bearer": "a bearer token, as `HTTPAuthorizationCredentials`",
    "digest": "HTTP Digest credentials, as `HTTPAuthorizationCredentials`",
    "oauth2": "the bearer token of the `Authorization` header, as a string",
    "openid": "the bearer token of the `Authorization` header, as a string",
    "custom": "no FastAPI class reads it: override its dependency to return the credential",
}
_RUNTIME_CLASSES: Final[dict[SchemeKind, str]] = {
    "basic": "OptionalHTTPBasic",
    "bearer": "ASCIIHTTPBearer",
    "digest": "ASCIIHTTPDigest",
    "oauth2": "OAuth2Bearer",
    "openid": "OpenIdConnectBearer",
}
_API_KEY_CLASSES: Final = {"header": "ASCIIAPIKeyHeader", "cookie": "ASCIIAPIKeyCookie"}
_CHALLENGES: Final[dict[SchemeKind, str]] = {
    "api_key": "APIKey",
    "basic": 'Basic charset="UTF-8"',
    "bearer": "Bearer",
    "digest": "Digest",
    "oauth2": "Bearer",
    "openid": "Bearer",
}
_SCHEME_FACTS: Final[dict[SchemeKind, tuple[str, ...]]] = {
    "bearer": ("bearerFormat", "description"),
    "oauth2": ("flows", "description"),
    "openid": ("openIdConnectUrl", "description"),
}


_SERVER_RUNTIME: Final = (
    "model_codecs/errors.py",
    "model_codecs/media.py",
    "model_codecs/parameters.py",
    "server/application.py",
    "server/openapi.py",
    "server/responses.py",
)
_SECURITY_RUNTIME: Final = ("server/security.py",)
_INPUT_RUNTIME: Final = (
    "model_codecs/parameter_reads.py",
    "model_codecs/unset.py",
    "server/errors.py",
    "server/requests.py",
)


def _constrained(value: TypeView) -> bool:
    """Return whether a type holds a constrained scalar, whose validating annotation the server spells itself.

    A tuple keeps the model's own annotation, which validates its constrained members as the model does.
    """
    match value:
        case ConstructorType():
            return value.base is not None
        case UnionType():
            return any(map(_constrained, value.members))
        case GenericType():
            return value.tuple_form != "fixed" and any(map(_constrained, value.arguments))
        case _:
            pass
    return False


def _plan_classes(plan: ServerPlan, written: set[str]) -> dict[str, str]:
    """Name each operation's plan class by its PascalCase name, unique among the module's classes.

    A name the model types write takes a `Model` suffix, then a number, as the model generator renames such a class.
    """
    scope = NameScope(spec.pascal for spec in plan.operations if spec.pascal not in written)
    return {
        spec.key: scope.claim(f"{spec.pascal}Model", camel=True) if spec.pascal in written else spec.pascal
        for spec in plan.operations
    }


def _chain(module: Module, members: Iterable[str]) -> str:
    """Return a union of support types as the model generator writes it, each member once in the order first seen."""
    parts = tuple(dict.fromkeys(members))
    return " | ".join(parts) if module.union("T", "U") == "T | U" else module.union(*parts)


def _reads_inputs(spec: OperationSpec) -> bool:
    """Return whether an operation reads an input through an adapter."""
    return (spec.body is not None and spec.body.decision.transport == "adapter") or any(
        argument.kind == "adapter" for argument in spec.arguments
    )


def _keeps_extras(spec: OperationSpec) -> bool:
    """Return whether an operation's response media, or chosen primary media, writes extras of Pydantic dataclasses."""
    primary = spec.primary
    return any(
        media is not None and media.extras and not bodyless
        for bodyless, media in (
            *((response.bodyless, default_media(response)) for response in spec.responses),
            *(((primary.bodyless, primary.media),) if primary is not None else ()),
        )
    )


def _route_names(spec: OperationSpec, group: GroupSpec) -> dict[str, str]:
    """Name what one route adder defines so that none equals the method, an argument, or another of its names."""
    scope = NameScope((spec.python_name, *(argument.name for argument in spec.arguments), *keyword.kwlist))
    return {
        key: scope.claim(base)
        for key, base in (
            ("router", "router"),
            ("wiring", "wiring"),
            ("service", group.stem),
            ("handler", f"{spec.python_name}_handler"),
            ("principal", f"{spec.python_name}_principal"),
            ("authorize", f"{spec.python_name}_authorize"),
            ("record", "parameters"),
        )
    }


class Module(TargetModule):
    """One generated server module: model types as the models spell them, with FastAPI's validating annotations.

    A constrained scalar validates as `Annotated[base, Field(...)]`, with `StringConstraints` for a string, its
    constraints split as the model generator splits them for a type alias, so it reads the same in one annotation with
    a FastAPI declaration. A type the planner rebuilt, such as a parameter type with its aliases inlined, is composed
    from its parts as the model generator composes types.
    """

    def static(self, value: TypeView) -> str:
        """Return the type type checkers read: a constrained scalar as its base."""
        match value:
            case ConstructorType() if value.hint is None and value.base is not None:
                return self.hint(value.base)
            case UnionType() | GenericType() if value.hint is None:
                return self.composed(value, self.static)
            case _:
                pass
        return self.hint(value)

    def annotation(self, value: TypeView, *metadata: str) -> str:
        """Return the annotation FastAPI validates with, joined by extra metadata such as a parameter declaration."""
        base, own = self.parts(value)
        if not (items := (*own, *metadata)):
            return base
        return subscript_text(self.name("typing", "Annotated"), (base, *items))

    def parts(self, value: TypeView) -> tuple[str, tuple[str, ...]]:
        """Return a type's validating base and the Annotated metadata that constrains a constrained scalar."""
        if isinstance(value, ConstructorType) and value.base is not None:
            return self.hint(value.base), self.constraints(value, value.base)
        return self.validating(value), ()

    def validating(self, value: TypeView) -> str:
        match value:
            case ConstructorType() if value.base is not None:
                return self.annotation(value)
            case UnionType() | GenericType() if value.hint is None or _constrained(value):
                return self.composed(value, self.validating)
            case _:
                pass
        return self.hint(value, static=False)

    def constraints(self, value: ConstructorType, base: BuiltinType | ImportedType) -> tuple[str, ...]:
        """Return the metadata of a constrained scalar's keywords, split as the model generator splits them."""
        keywords = dict(value.keywords)
        name = base.name if isinstance(base, BuiltinType) else base.import_.import_
        raw = {key: item.value if isinstance(item, LiteralScalar) else item for key, item in keywords.items()}
        field, multiple_of = annotated_constraint_metadata(name, raw)
        callable_ = value.callable.import_
        metadata = (
            self.imported(callable_)
            if callable_.import_ in _METADATA
            else self.name("pydantic", "StringConstraints" if name == "str" else "Field")
        )
        found: list[str] = []
        if field:
            found.append(call_text(metadata, (keyword_argument(key, self.argument(keywords[key])) for key in field)))
        if multiple_of is not None:
            found.append(f"{self.name('annotated_types', 'MultipleOf')}({self.argument(keywords['multiple_of'])})")
        return tuple(found)


class UserModule(Module):
    """A module of the user's beside the server package, which imports the package's names by their absolute paths.

    The names a method signature takes from the package, such as `HTTPResult`, are the ones the package exports.
    """

    def __init__(self, types: TypeNames, reserved: Iterable[str], package: str) -> None:
        """Keep the server package the module imports from."""
        super().__init__(types, reserved)
        self.package = package

    def local(self, module: str, name: str) -> str:  # noqa: ARG002
        """Return the local name of a name the server package exports, imported from the package."""
        return self.name(self.package, name)


@dataclass(frozen=True, slots=True)
class Builder:
    """A keyword-only builder function: `build_router` or `create_app`."""

    name: str
    parameters: tuple[Parameter, ...]
    returns: str


@dataclass(frozen=True, slots=True)
class Lookup:
    """The call that looks up and checks one operation's service method."""

    function: str
    method: str
    label: str
    keywords: str
    asynchronous: bool


@dataclass(frozen=True, slots=True)
class Principal:
    """The dependency that authorizes one operation from its schemes' credentials."""

    name: str
    authorize: str
    authenticate: str
    parameters: tuple[Parameter, ...]
    requirements: str
    credentials: str
    challenge: str
    returns: str


@dataclass(frozen=True, slots=True)
class Endpoint:
    """The endpoint function FastAPI calls for one operation.

    `accepted` names the call that returns the adapter parameter record, the parameter `record`, or raises the records
    of its rejected values; it is empty for an operation without adapter parameters.
    """

    name: str
    asynchronous: bool
    parameters: tuple[Parameter, ...]
    record: str
    accepted: str


@dataclass(frozen=True, slots=True)
class Call:
    """The endpoint's call of the service method, dispatched with the operation's responses plan."""

    dispatch: str
    arguments: tuple[Keyword, ...]
    responses: str


@dataclass(frozen=True, slots=True)
class Registration:
    """The route registration of one operation; without a response model, the response class answers."""

    name: str
    path: str
    methods: str
    status_code: str
    response_model: str
    response_class: str
    keywords: tuple[Keyword, ...]


@dataclass(frozen=True, slots=True)
class Route:
    """One operation's route adder: its local names, lookup, principal, endpoint, call, and registration."""

    adder: str
    router: str
    wiring: str
    service: str
    protocol: str
    group: str
    handler: str
    lookup: Lookup
    principal: Principal | None
    endpoint: Endpoint
    call: Call
    registration: Registration


@dataclass(frozen=True, slots=True)
class RouteEntry:
    """One entry of a router module's route tables: the operation's name and its adder."""

    name: str
    adder: str


@dataclass(frozen=True, slots=True)
class Method:
    """One abstract service method."""

    name: str
    asynchronous: bool
    parameters: tuple[Parameter, ...]
    returns: str
    docstring: str


@dataclass(frozen=True, slots=True)
class Service:
    """One router group's service Protocol."""

    name: str
    base: str
    docstring: str
    methods: tuple[Method, ...]


@dataclass(frozen=True, slots=True)
class BodyPlan:
    """The adapter body of one operation plan."""

    media: str
    optional: bool


@dataclass(frozen=True, slots=True)
class ResponsesPlan:
    """The responses plan of one operation: declared responses, primary status and media, HEAD, and bare values."""

    responses: str
    primary: str
    media: str
    head: bool
    bare: bool


@dataclass(frozen=True, slots=True)
class Plan:
    """One operation's plan class in the contract module."""

    class_name: str
    operation: str
    parameters: tuple[Parameter, ...]
    arguments: str
    path: str
    body: BodyPlan | None
    responses: ResponsesPlan


@dataclass(frozen=True, slots=True)
class Scheme:
    """One scheme's security dependency: a FastAPI security class instance, or a function without a class."""

    name: str
    scheme: str
    class_name: str
    keywords: tuple[Keyword, ...]


@dataclass(frozen=True, slots=True)
class Owned:
    """One module of the user's that `main.py` imports: the class of a group, or the authorize function.

    `keyword` passes it to `create_app`, `base` is the class a class implements, none for the function, `alias` is its
    name in `main.py`, and `source` is the stub generation writes while the module is missing.
    """

    module: str
    name: str
    alias: str
    keyword: str
    base: str
    source: str

    @property
    def stem(self) -> str:
        """Return the module's name within its package."""
        return self.module.rpartition(".")[2]

    @property
    def path(self) -> PurePosixPath:
        """Return the module's file relative to the directory that holds the server package."""
        return PurePosixPath(SERVICES, f"{self.stem}.py")

    @property
    def file(self) -> str:
        """Return the module's file relative to the server package, where its README is."""
        return f"../{self.path}"

    @property
    def stub(self) -> str:
        """Return the stub as generation writes it, formatted like the other generated modules."""
        return implementation_text(self.path)


class ServerRenderer:  # ruff: ignore[too-many-public-methods]
    """Render every module of one server package from its plan, codec plan, and wire plan."""

    def __init__(
        self,
        *,
        config: FastAPIConfig,
        backend: PydanticBackend,
        plan: ServerPlan,
        batch: GeneratedTypeContractBatch,
        wire: WirePlan,
        types: TypeNames,
        templates: TemplateOverlay | None = None,
        document: str = "{}",
        use_schema_description: bool = False,
        use_single_line_docstring: bool = False,
        dependencies: tuple[str, ...] = (),
    ) -> None:
        """Keep the plans.

        The overrides of a custom template directory replace builtin roles. `document` is the JSON text of the source
        document the application serves. The docstring settings are the models' own: a service method documents its
        operation's summary and description with `use_schema_description`, its route otherwise. `dependencies` are the
        package's runtime requirements, which the README lists as the `uv add` notice prints them.
        """
        self.config = config
        self.backend = backend
        self.plan = plan
        self.role: Role = roles(templates)
        self.document = document
        self.batch = batch
        self.wire = wire
        self.types = types
        self.use_schema_description = use_schema_description
        self.use_single_line_docstring = use_single_line_docstring
        self.dependencies = dependencies
        self.classes = _plan_classes(plan, {name for module, name in types.fixed if module is not None})
        self.scheme_names = {scheme.name: scheme.python_name for scheme in plan.schemes}

    def file(self, path: PurePosixPath, kind: str, module: Templated) -> RenderedFile:
        """Return one generated file of the package, rendered through its role."""
        return RenderedFile(path=path, kind=kind, text=module.render(self.role))

    def files(self) -> tuple[RenderedFile, ...]:
        """Return every rendered server file in the fixed artifact order."""
        generated = PurePosixPath("_generated")
        files = (
            self.file(PurePosixPath("__init__.py"), "package", self.package()),
            self.file(PurePosixPath("application.py"), "application", self.application()),
            *self.routers(),
            self.file(
                generated / "__init__.py", "package", self.facade("_generated", "Generated plans of this package.")
            ),
            self.file(generated / "contract.py", "contract", self.contract()),
            self.file(generated / "openapi.py", "openapi", self.openapi()),
            RenderedFile(path=generated / "openapi.json", kind="document", text=self.document),
            *((self.file(PurePosixPath("security.py"), "security", self.security()),) if self.plan.schemes else ()),
            self.file(PurePosixPath("services.py"), "services", self.services_module()),
            self.file(PurePosixPath("main.py"), "entrypoint", self.main()),
            self.file(PurePosixPath("README.md"), "readme", self.readme()),
        )
        return (*files, *self.runtime())

    @property
    def services_package(self) -> str:
        """Return the package of the user's implementations: `services`, beside the server package."""
        return services_package(self.config.package)

    @cached_property
    def owned(self) -> tuple[Owned, ...]:
        """Return the modules of the user's that `main.py` imports, each with the stub generation writes for it.

        A router group's class takes the name of its Protocol without the `Service` suffix and lives in the module of
        the group's stem; the operations of a secured document also need the authorize function.
        """
        services, scope = self.services_package, NameScope(keyword.kwlist)
        owned: list[Owned] = []
        for group in self.plan.groups:
            name = _implementation(group)
            alias = scope.claim(name)
            base = subscript_text(group.service, ("object",)) if group.secured else group.service
            source = self.stub(group, name).render(self.role)
            owned.append(Owned(f"{services}.{group.stem}", name, alias, group.stem, base, source))
        if self.plan.schemes:
            source = self.authorize_stub().render(self.role)
            owned.append(Owned(f"{services}.authorize", "authorize", "authorize", "authorize", "", source))
        return tuple(owned)

    def stub(self, group: GroupSpec, name: str) -> Templated:
        """Return the module generation writes once for a router group: its class with a stub for each method.

        Each method has the signature of the Protocol's, with `object` for the principal a secured group receives.
        """
        package = self.config.package
        reserved = {name, *(spec.python_name for spec in group.operations)}
        reserved.update(argument.name for spec in group.operations for argument in spec.arguments)
        module = UserModule(self.types, reserved, package)
        protocol = module.name(f"{package}.services", group.service)
        return templated(
            "implementation.jinja2",
            implementation_template.render_with_scope,
            protocol=group.service,
            services=f"{package}.services",
            entrypoint=f"{package}.main",
            name=name,
            base=subscript_text(protocol, ("object",)) if group.secured else protocol,
            methods="every operation" if self.config.layout == "single" else f"the {group.stem} operations",
            protocol_methods=[self.method(module, spec, "object") for spec in group.operations],
            override=module.name("typing_extensions", "override"),
            imports=module.imports(),
        )

    def authorize_stub(self) -> Templated:
        """Return the module generation writes once for the authorize function of a secured document."""
        package = self.config.package
        module = UserModule(self.types, {"authorize", "requirement_sets", "credentials"}, package)
        return templated(
            "authorize.jinja2",
            authorize_template.render_with_scope,
            package=package,
            entrypoint=f"{package}.main",
            requirement_sets=module.name(package, "RequirementSets"),
            credentials=module.name(package, "Credentials"),
            imports=module.imports(),
        )

    def implementations(self) -> tuple[RenderedFile, ...]:
        """Return the user modules `main.py` imports, with stubs, and their package, beside the server package."""
        if not (owned := self.owned):
            return ()
        docstring = implementations_docstring(self.config.package)
        return (
            self.file(PurePosixPath(SERVICES, "__init__.py"), "package", self.facade(self.services_package, docstring)),
            *(RenderedFile(path=item.path, kind="implementation", text=item.source) for item in owned),
        )

    def next_steps(self) -> NextSteps:
        """Return the README, the entrypoint and its application, and the implementations it imports."""
        return NextSteps(
            readme=Path("README.md"),
            app=f"{self.config.package}.main:app",
            entrypoint=Path("main.py"),
            implementations=tuple(
                Implementation(module=item.module, name=item.name, path=Path(SERVICES, f"{item.stem}.py"))
                for item in self.owned
            ),
        )

    def main(self) -> Templated:
        """Return the entrypoint: the application of `create_app` with an instance of each implementation."""
        owned = self.owned
        assert self.batch.names is not None
        target = self.batch.names.python_version
        module = Module(self.types, {"app", "error", *(item.alias for item in owned)}, level=1, hints=False)
        create_app = module.local("application", "create_app")
        missing = module.local("_runtime.server.application", "missing_implementation") if owned else ""
        return templated(
            "main.jinja2",
            main_template.render_with_scope,
            app=f"{self.config.package}.main:app",
            services=self.services_package,
            implementations=sorted(owned, key=lambda item: casefold(item.module, target)),
            table=[Keyword(stable_repr(item.module), stable_repr(item.name)) for item in owned],
            missing=missing,
            create_app=create_app,
            arguments=[Keyword(item.keyword, f"{item.alias}()" if item.base else item.alias) for item in owned],
            imports=module.imports(),
        )

    @staticmethod
    def facade(module: str, docstring: str, imports: str = "", exports: Iterable[str] = ()) -> Templated:
        """Return a package initializer of the facade role: its docstring, imports, and exports."""
        return templated(
            "facade.jinja2",
            facade_template.render_with_scope,
            module=module,
            docstring=docstring,
            imports=imports,
            exports=list(exports),
        )

    def package(self) -> Templated:
        """Return the package initializer, which exports the security aliases only when a scheme is used.

        Its docstring names the package, so that generation finds the server package that uses a `services` package
        beside it, whatever the name of its directory.
        """
        module = Module(self.types, level=1, hints=False)
        security = _SECURITY_NAMES if self.plan.schemes else ()
        names = sorted((*_PACKAGE_NAMES, *security))
        exported = sorted((
            *(module.local("application", name) for name in names),
            module.local("_runtime.server.responses", "HTTPResult"),
        ))
        return self.facade("", server_docstring(self.config.package), module.imports(), exported)

    @staticmethod
    def openapi() -> Templated:
        """Return the module of the served document, which reads `openapi.json` beside it on first use."""
        return templated("openapi.jinja2", openapi_template.render_with_scope)

    def readme(self) -> Templated:
        """Return the README of the target root: the operations, how to implement and connect them, and regeneration."""
        plan, config = self.plan, self.config
        info = dict(plan.info)
        groups, owned = plan.groups, self.owned

        def arguments(prefix: str) -> str:
            return ", ".join(
                keyword_argument(item.keyword, f"{prefix}{item.alias}()" if item.base else item.alias) for item in owned
            )

        return templated(
            "readme.jinja2",
            readme_template.render_with_scope,
            title=info.get("title", config.package),
            package=config.package,
            model_package=config.model_package,
            backend=self.backend,
            operations=[
                {
                    "service": group.service,
                    "name": spec.python_name,
                    "method": spec.contract.method.upper(),
                    "path": spec.contract.path.replace("|", "\\|"),
                    "key": spec.key.replace("|", "\\|"),
                }
                for group in plan.groups
                for spec in group.operations
            ],
            services=[
                {
                    "module": item.module,
                    "name": item.name,
                    "implementation": item.alias,
                    "method": group.operations[0].python_name,
                }
                for group, item in zip(groups, owned, strict=False)
            ],
            services_package=self.services_package,
            owned=owned,
            app=f"{config.package}.main:app",
            top_level="." not in config.package,
            arguments=arguments(""),
            fakes=arguments("Fake"),
            dependencies=list(self.dependencies),
            schemes=[{"name": scheme.name, "credential": _credential(scheme)} for scheme in plan.schemes],
            forms=any(spec.body is not None and spec.body.form for spec in plan.operations),
            raw_request=any(
                spec.body is not None and spec.body.decision.transport == "raw_request" for spec in plan.operations
            ),
        )

    def runtime(self) -> Iterator[RenderedFile]:
        """Copy the server runtime, with security for schemes and the request adapters when an operation uses them.

        The serializer that writes the extra members of Pydantic dataclasses comes when a response writes them.
        """
        security = _SECURITY_RUNTIME if self.plan.schemes else ()
        inputs = _INPUT_RUNTIME if any(map(_reads_inputs, self.plan.operations)) else ()
        extras = EXTRAS.paths if any(map(_keeps_extras, self.plan.operations)) else ()
        yield from runtime_files((*_SERVER_RUNTIME, *security, *inputs, *extras))

    def application(self) -> Templated:
        """Return the application module, rendered from its builtin template.

        The router modules come first, so the names they take keep every other import away from the builders'
        service arguments, which share their names.
        """
        single = self.config.layout == "single"
        groups = self.plan.groups
        services = [group.stem for group in groups]
        services_name = NameScope({*BUILDER_NAMES, *services}).claim("Services")
        module = Module(self.types, {*BUILDER_NAMES, services_name, *(services if single else ())}, level=1)
        modules = [] if single else [module.local("routers", stem) for stem in services]
        routes = (
            [f"*{module.local('routes', table)}" for table in _ROUTE_TABLES]
            if single
            else [f"*{name}.{table}" for table in _ROUTE_TABLES for name in modules]
        )
        secured = bool(self.plan.schemes)
        final = module.name("typing", "Final")
        options = subscript_text("dict", ("str", module.name("typing", "Any")))
        info = dict_display((stable_repr(key), stable_repr(value)) for key, value in self.plan.info)
        router = module.name("fastapi", "APIRouter")
        fastapi = module.name("fastapi", "FastAPI")
        exports = sorted({
            *(stable_repr(module.local(*item)) for item in (*_EXPORTS, *(_SECURITY_EXPORTS if secured else ()))),
            "'build_router'",
            "'create_app'",
        })
        any_ = module.name("typing", "Any")
        return templated(
            "application.jinja2",
            application_template.render_with_scope,
            final=final,
            options=options,
            routes=routes,
            info=info,
            build_router=_builder(module, "build_router", router, groups, secured=secured),
            build=module.local("_runtime.server.application", "build"),
            **_services_type(module, services_name, groups),
            services=call_text(services_name, (f"{stem}={stem}" for stem in services)),
            settings=_settings(secured=secured),
            create_app=_builder(
                module,
                "create_app",
                fastapi,
                groups,
                Parameter("source_openapi", "bool", "True"),
                Parameter("**fastapi_kwargs", any_),
                secured=secured,
                dependencies=False,
            ),
            arguments=(*services, *_settings(secured=secured, dependencies=False)),
            fastapi=fastapi,
            error_handlers=module.local("_runtime.server.application", "error_handlers"),
            serve_source_openapi=module.local("_generated.openapi", "serve_source_openapi"),
            exports=exports,
            imports=module.imports(),
        )

    def routers(self) -> Iterator[RenderedFile]:
        """Return the router modules: one routes module, or a package with one module per group."""
        if self.config.layout == "single":
            group = self.plan.groups[0] if self.plan.groups else None
            yield self.file(PurePosixPath("routes.py"), "router", self.router(group, level=1))
            return
        yield self.file(PurePosixPath("routers/__init__.py"), "package", self.facade("routers", _ROUTERS_DOCSTRING))
        for group in self.plan.groups:
            yield self.file(PurePosixPath("routers", f"{group.stem}.py"), "router", self.router(group, level=2))

    def router(self, group: GroupSpec | None, *, level: int) -> Templated:
        """Return one router module, rendered from its builtin template."""
        operations = () if group is None else group.operations
        groups = () if group is None else (group,)
        services = [group.stem for group in groups]
        secured = any(group.secured for group in groups)
        reserved = {*BUILDER_NAMES, *services}
        names = [] if group is None else [_route_names(spec, group) for spec in operations]
        for spec, locals_ in zip(operations, names, strict=True):
            reserved.update((
                spec.python_name,
                f"_add_{spec.python_name}",
                *(argument.name for argument in spec.arguments),
                *locals_.values(),
            ))
        services_name = NameScope(reserved).claim("Services")
        reserved.add(services_name)
        module = Module(self.types, reserved, level=level)
        routes = (
            []
            if group is None
            else [self.route(module, spec, group, locals_) for spec, locals_ in zip(operations, names, strict=True)]
        )
        entries = {
            templated: [
                RouteEntry(stable_repr(spec.python_name), f"_add_{spec.python_name}")
                for spec in operations
                if spec.route.templated is templated
            ]
            for templated in (False, True)
        }
        name = "every operation" if group is None or self.config.layout == "single" else f"the {group.stem} operations"
        router = module.name("fastapi", "APIRouter")
        final = module.name("typing", "Final")
        return templated(
            "router.jinja2",
            router_template.render_with_scope,
            docstring=f"Endpoints of {name}; regenerate them instead of editing.",
            routes=routes,
            api_router=router,
            **_services_type(module, services_name, groups),
            wiring=_wiring(module, services_name, secured=secured),
            final=final,
            literal=entries[False],
            templated=entries[True],
            builder=_builder(module, "build_router", router, groups, secured=secured),
            group=name,
            build=module.local("_runtime.server.application", "build"),
            services=call_text(services_name, (f"{stem}={stem}" for stem in services)),
            settings=_settings(secured=secured),
            imports=module.imports(),
        )

    def route(self, module: Module, spec: OperationSpec, group: GroupSpec, names: dict[str, str]) -> Route:
        """Return the records of one operation's route adder: method lookup, principal, endpoint, and registration."""
        plan = f"{module.local('_generated', 'contract')}.{self.classes[spec.key]}"
        handler, record = names["handler"], names["record"]
        principal = "" if spec.security is None else names["principal"]
        asynchronous = spec.mode == "async"
        label = f"The {group.stem}.{spec.python_name} method of {_label(spec.contract)}"
        lookup = Lookup(
            module.local("_runtime.server.application", "checked"),
            spec.python_name,
            stable_repr(label),
            stable_repr(tuple(argument.name for argument in spec.arguments)),
            asynchronous,
        )
        parameters = [
            self.parameter(module, spec, argument, plan, principal)
            for argument in spec.arguments
            if argument.kind not in {"media_type", "adapter"}
        ]
        accepted = ""
        if any(argument.kind == "adapter" for argument in spec.arguments):
            annotated, depends = module.name("typing", "Annotated"), module.name("fastapi", "Depends")
            parameters.append(
                Parameter(record, subscript_text(annotated, (f"{plan}.Parameters", f"{depends}({plan}.PARAMETERS)")))
            )
            accepted = module.local("_runtime.server.requests", "accepted")
        call = Call(
            module.local("_runtime.server.responses", "dispatch"),
            tuple(Keyword(argument.name, _value(spec, argument, record)) for argument in spec.arguments),
            f"{plan}.RESPONSES",
        )
        return Route(
            adder=f"_add_{spec.python_name}",
            router=names["router"],
            wiring=names["wiring"],
            service=names["service"],
            protocol=_service(module, group),
            group=stable_repr(group.stem),
            handler=handler,
            lookup=lookup,
            principal=None if not principal else self.principal(module, spec, names),
            endpoint=Endpoint(spec.python_name, asynchronous, tuple(parameters), record, accepted),
            call=call,
            registration=_registration(module, spec),
        )

    def principal(self, module: Module, spec: OperationSpec, locals_: dict[str, str]) -> Principal:
        """Return the dependency that authorizes an operation from the credentials of its schemes' dependencies.

        The authorize callback is taken from the wiring first, so a router without one fails as it registers.
        """
        assert spec.security is not None
        requirements = spec.security.requirements
        scopes: dict[str, dict[str, None]] = {}
        for requirement in requirements:
            for scheme, needed in requirement:
                scopes.setdefault(scheme, {}).update(dict.fromkeys(needed))
        schemes = {scheme.name: scheme for scheme in self.plan.schemes}
        objects = {scheme: module.local("security", self.scheme_names[scheme]) for scheme in scopes}
        annotated, depends = module.name("typing", "Annotated"), module.name("fastapi", "Security")
        anonymous = spec.security.anonymous
        authenticate = module.local(
            "_runtime.server.security", "authenticate_anonymous" if anonymous else "authenticate"
        )
        authorize = locals_["authorize"]
        scope = NameScope((authorize, authenticate, *objects.values(), *keyword.kwlist))
        names: dict[str, str] = {}
        parameters: list[Parameter] = []
        for scheme, needed in scopes.items():
            local = names[scheme] = scope.claim(self.scheme_names[scheme])
            arguments = objects[scheme] + (f", scopes={stable_repr(list(needed))}" if needed else "")
            kind = _credential_type(module, schemes[scheme])
            parameters.append(Parameter(local, subscript_text(annotated, (kind, f"{depends}({arguments})"))))
        challenge = ", ".join(
            dict.fromkeys(_CHALLENGES[kind] for scheme in scopes if (kind := schemes[scheme].kind) in _CHALLENGES)
        )
        return Principal(
            name=locals_["principal"],
            authorize=authorize,
            authenticate=authenticate,
            parameters=tuple(parameters),
            requirements=stable_repr(requirements),
            credentials=dict_display((stable_repr(scheme), names[scheme]) for scheme in scopes),
            challenge="" if anonymous else stable_repr(challenge),
            returns=_principal_type(module, spec),
        )

    def security(self) -> Templated:
        """Return the security module: one overridable FastAPI dependency for each scheme the operations use."""
        module = Module(self.types, set(self.scheme_names.values()), level=1)
        schemes = [_scheme(module, scheme, self.scheme_names[scheme.name]) for scheme in self.plan.schemes]
        return templated(
            "security.jinja2",
            security_template.render_with_scope,
            schemes=schemes,
            exports=[stable_repr(name) for name in sorted(self.scheme_names.values())],
            imports=module.imports(),
        )

    def parameter(
        self, module: Module, spec: OperationSpec, argument: Argument, plan: str, principal: str
    ) -> Parameter:
        """Return the endpoint parameter of one handler argument that FastAPI or an adapter supplies."""
        if argument.kind == "request":
            return Parameter("request", module.name("fastapi", "Request"))
        if argument.kind == "principal":
            annotated, depends = module.name("typing", "Annotated"), module.name("fastapi", "Depends")
            return Parameter(
                "principal", subscript_text(annotated, (_principal_type(module, spec), f"{depends}({principal})"))
            )
        if argument.native is not None:
            assert argument.parameter is not None
            return _native(module, argument.name, argument.native, argument.parameter.plan)
        body = spec.body
        assert body is not None
        annotated = module.name("typing", "Annotated")
        if body.decision.transport == "fastapi_native":
            media = body.media[0]
            api = module.name("fastapi", "Form" if body.form else "Body")
            annotation = subscript_text(
                annotated,
                (_body(module, media, required=body.required), f"{api}(media_type={stable_repr(media.media_type)})"),
            )
            return Parameter(argument.name, annotation, "" if body.required else "None")
        depends = module.name("fastapi", "Depends")
        kind = self.body_type(module, body)
        if len(body.media) > 1:
            media_type = module.optional("str")
            received = (subscript_text("tuple", (media_type, kind)), f"{depends}({plan}.BODY.receive)")
            return Parameter(argument.name, subscript_text(annotated, received))
        return Parameter(argument.name, subscript_text(annotated, (kind, f"{depends}({plan}.BODY)")))

    def body_type(self, module: Module, body: BodySpec) -> str:
        """Return the type the handler receives for a body, with None for an optional one.

        A body that declares no media carries none, as the client takes none for it: its type is None, required or not.
        """
        if not body.media:
            return "None"
        kinds = module.union(*(self.media_type(module, media) for media in body.media))
        if body.required or any(admits_none(_payload(media)) for media in body.media):
            return kinds
        return module.optional(kinds)

    @staticmethod
    def media_type(module: Module, media: MediaSpec) -> str:
        """Return one media's payload type: the model's type, or the media surface without a schema."""
        if (value := _payload(media)) is None:
            return module.name("typing", "Any") if media.kind == "json" else "str" if media.kind == "text" else "bytes"
        return module.static(value)

    def services_module(self) -> Templated:
        """Return the services module: one Protocol per router group with an abstract method per operation."""
        groups = self.plan.groups
        reserved = {"PrincipalT_contra", *(group.service for group in groups)}
        for spec in self.plan.operations:
            reserved.update(argument.name for argument in spec.arguments)
        module = Module(self.types, reserved, level=1)
        protocol = module.name("typing", "Protocol")
        single = self.config.layout == "single"
        protocols = [
            Service(
                name=group.service,
                base=subscript_text(protocol, ("PrincipalT_contra",)) if group.secured else protocol,
                docstring=f"Implement {'every operation' if single else f'the {group.stem} operations'}: "
                "subclass this Protocol, or give an object its methods.",
                methods=tuple(self.method(module, spec) for spec in group.operations),
            )
            for group in groups
        ]
        return templated(
            "services.jinja2",
            services_template.render_with_scope,
            typevar=module.name("typing_extensions", "TypeVar") if any(group.secured for group in groups) else "",
            abstract=module.name("abc", "abstractmethod"),
            protocol_type=protocol,
            protocols=protocols,
            imports=module.imports(),
        )

    def method(self, module: Module, spec: OperationSpec, principal: str = "PrincipalT_contra") -> Method:
        """Return one operation's method: the keyword-only arguments the endpoint passes and the results it takes.

        A secured operation's principal argument has the `principal` type.
        """
        return Method(
            name=spec.python_name,
            asynchronous=spec.mode == "async",
            parameters=tuple(self.parameters(module, spec, principal)),
            returns=_chain(module, self.results(module, spec)),
            docstring=format_docstring(
                operation_docstring(spec.contract, schema=self.use_schema_description, verb=SERVER.verb),
                8,
                use_single_line_docstring=self.use_single_line_docstring,
            ),
        )

    def parameters(self, module: Module, spec: OperationSpec, principal: str) -> list[Parameter]:
        """Return the keyword-only parameters of one operation's method, typed as the endpoint passes them."""
        return [
            Parameter(argument.name, self.surface(module, spec, argument, principal)) for argument in spec.arguments
        ]

    def surface(self, module: Module, spec: OperationSpec, argument: Argument, principal: str) -> str:
        """Return the type a method receives for one argument."""
        match argument.kind:
            case "request":
                return module.name("fastapi", "Request")
            case "principal":
                return _optional_principal(module, spec, principal)
            case "native" | "adapter" if argument.parameter is not None:
                return _parameter_type(module, argument.parameter)
            case "media_type":
                return module.optional("str")
            case _:
                pass
        body = spec.body
        assert body is not None
        return self.body_type(module, body)

    def results(self, module: Module, spec: OperationSpec) -> list[str]:
        """Return the members of a method's result type, in the order the result type spells them."""
        payloads = dict.fromkeys(
            self.media_type(module, media)
            for response in spec.responses
            if not response.bodyless and (media := default_media(response)) is not None
        )
        result = subscript_text(
            module.local("_runtime.server.responses", "HTTPResult"), (module.union(*payloads) or "None",)
        )
        return [*self.bare(module, spec), result, module.name("fastapi.responses", "Response")]

    def bare(self, module: Module, spec: OperationSpec) -> list[str]:
        """Return the members of the type a method returns bare: the primary payload, None, or nothing.

        A payload that accepts null through its model, such as a nullable root model, also takes None.
        """
        if (primary := spec.primary) is None:
            return []
        if (media := primary.media) is None or primary.bodyless:
            return ["None"]
        payload = self.media_type(module, media)
        if primary.null and (value := _payload(media)) is not None and not admits_none(value):
            return [payload, "None"]
        return [payload]

    def contract(self) -> Templated:
        """Return the contract module: the dependency keys, and each operation's plans and request adapters."""
        reserved = {"OperationDependencies", *self.classes.values()}
        module = Module(self.types, reserved, level=2)
        typed_dict = module.name("typing", "TypedDict")
        dependencies = [
            Parameter(stable_repr(spec.python_name), _dependency_sequence(module)) for spec in self.plan.operations
        ]
        plans = [self.operation_plan(module, spec, self.classes[spec.key]) for spec in self.plan.operations]
        adapters = any(plan.parameters for plan in plans)
        bodies = any(plan.body is not None for plan in plans)
        requests = "_runtime.server.requests"
        return templated(
            "contract.jinja2",
            contract_template.render_with_scope,
            typed_dict=typed_dict,
            dependencies=dependencies,
            plans=plans,
            final=module.name("typing", "Final") if plans else "",
            dataclass=module.name("dataclasses", "dataclass") if adapters else "",
            parameter_adapter=module.local(requests, "ParameterAdapter") if adapters else "",
            body_adapter=module.local(requests, "BodyAdapter") if bodies else "",
            operation_responses=module.local("_runtime.server.responses", "OperationResponses") if plans else "",
            imports=module.imports(),
        )

    @staticmethod
    def operation_plan(module: Module, spec: OperationSpec, name: str) -> Plan:
        """Return one operation's plan class: adapter parameter record, request adapters, and responses."""
        adapters = [argument for argument in spec.arguments if argument.kind == "adapter"]
        parameters = tuple(
            Parameter(argument.name, _parameter_type(module, argument.parameter)) for argument in adapters
        )
        body = None
        if spec.body is not None and spec.body.decision.transport == "adapter":
            body = BodyPlan(_body_media(module, spec.body), optional=not spec.body.required)
        return Plan(
            class_name=name,
            operation=spec.python_name,
            parameters=parameters,
            arguments=_parameter_arguments(module, adapters) if adapters else "",
            path=_raw_path(module, spec, adapters) if adapters else "",
            body=body,
            responses=_responses_plan(module, spec),
        )


def _responses_plan(module: Module, spec: OperationSpec) -> ResponsesPlan:
    """Return the OperationResponses keywords of one operation: each declared response's default media and model.

    A primary response the route sends itself with a chosen media other than its default also declares that media.
    """
    responses = [
        (
            stable_repr(response.status),
            _declared(module, None if response.bodyless else default_media(response), null=response.null),
        )
        for response in spec.responses
    ]
    status = media = ""
    if (primary := spec.primary) is not None and not spec.native_primary:
        status = str(primary.status)
        if (
            (chosen := primary.media) is not None
            and chosen is not default_media(primary.response)
            and not primary.bodyless
        ):
            media = _declared(module, chosen, null=primary.null)
    return ResponsesPlan(
        responses=dict_display(responses),
        primary=status,
        media=media,
        head=spec.head,
        bare=primary is not None,
    )


def _declared(module: Module, media: MediaSpec | None, *, null: bool) -> str:
    """Return the Declared value of a response's media, its kind, charset, and model, or of a response without one."""
    entries: list[str] = []
    if media is not None:
        entries.append(f"media_type={stable_repr(media.media_type)}")
        if media.kind != "json":
            entries.append(f"kind={stable_repr(media.kind)}")
        if (encoding := charset(media.media_type, as_written=True)) != "utf-8":
            entries.append(f"charset={stable_repr(encoding)}")
        if (value := _checked(media)) is not None:
            entries.append(f"model={module.annotation(value)}")
        if media.extras:
            entries.append(f"dump={module.local(EXTRAS.module, EXTRAS.writer)}")
        if null:
            entries.append("null=True")
    return call_text(module.local("_runtime.server.responses", "Declared"), entries)


def _implementation(group: GroupSpec) -> str:
    return group.service.removesuffix("Service") or "Operations"


def _credential(scheme: SchemeSpec) -> str:
    if scheme.kind != "api_key":
        return _CREDENTIALS[scheme.kind]
    place = "query parameter" if scheme.location == "query" else scheme.location
    return f"an API key in the `{scheme.parameter}` {place}"


def _native(module: Module, name: str, field: NativeField, plan: ParameterPlan | None) -> Parameter:
    keywords = [f"alias={stable_repr(field.alias)}"]
    if field.api == "Header":
        keywords.append("convert_underscores=False")
    keywords.extend(keyword_argument(key, stable_repr(value)) for key, value in field.keywords)
    if field.default is Default.ABSENT:
        parts: tuple[str, ...] = (_none(module, module.annotation(field.type), field.type),)
        default = "None"
    else:
        base, metadata = module.parts(styled_without_none(field.type, plan) or field.type)
        parts = (base, *metadata)
        default = _default_value(module, field.default) or ""
    declaration = call_text(module.name("fastapi", field.api), keywords)
    return Parameter(name, subscript_text(module.name("typing", "Annotated"), (*parts, declaration)), default)


def _checked(media: MediaSpec) -> TypeView | None:
    """Return the model type that validates a media's body: any but raw bytes the models leave unconstrained."""
    return None if (use := coded_use(media.kind, media.use)) is None else use.type


def _payload(media: MediaSpec) -> TypeView | None:
    """Return the model type of a media's payload, or None for binary media and media without a schema."""
    return None if media.kind == "binary" or media.use is None else media.use.type


def _none(module: Module, text: str, value: TypeView | None) -> str:
    """Return a runtime annotation that also takes None, as FastAPI declares an optional input."""
    return text if admits_none(value) else module.optional(text)


def _body(module: Module, media: MediaSpec, *, required: bool) -> str:
    value = None if media.use is None else media.use.type
    text = module.name("typing", "Any") if value is None else module.annotation(value)
    return text if required else _none(module, text, value)


def _adapter(module: Module, value: TypeView) -> str:
    return f"{module.name('pydantic', 'TypeAdapter')}({module.annotation(value)})"


def _default(module: Module, value: LiteralScalar | LiteralSequence) -> str:
    if isinstance(value, LiteralScalar):
        return module.argument(value)
    return list_display(module.argument(item) for item in value.items if isinstance(item, LiteralScalar))


def _default_value(module: Module, default: ParameterDefault) -> str | None:
    """Return the expression of a parameter's default, or None without one.

    A root model takes the schema's default unvalidated, as pydantic leaves defaults, or its own; an enum type takes
    the members the default names.
    """
    match default:
        case LiteralScalar() | LiteralSequence():
            return _default(module, default)
        case RootDefault():
            model = module.annotation(default.type)
            literal = default.literal
            return f"{model}()" if literal is None else f"{model}.model_construct({_default(module, literal)})"
        case MemberDefault():
            enum, literal = module.annotation(default.type), default.literal
            if isinstance(literal, LiteralScalar):
                return f"{enum}({module.argument(literal)})"
            items = (item for item in literal.items if isinstance(item, LiteralScalar))
            return list_display(f"{enum}({module.argument(item)})" for item in items)
        case _:
            pass
    return None


def _parameter_type(module: Module, parameter: ParameterSpec | None) -> str:
    """Return the type a method receives for a parameter: the model's type, or Any without one, with None if absent.

    A required parameter written by its style receives its type without None (`styled_without_none`).
    """
    assert parameter is not None
    if parameter.type is not None:
        text = module.static(styled_without_none(parameter.type, parameter.plan) or parameter.type)
    elif parameter.plan is not None and media_kind(parameter.plan.content_media_type or "text/plain") == "text":
        text = "str"
    else:
        text = module.name("typing", "Any")
    if parameter.required or parameter.default is not Default.ABSENT or admits_none(parameter.type):
        return text
    return module.optional(text)


def _parameter_arguments(module: Module, adapters: Sequence[Argument]) -> str:
    """Return the ParameterArgument constructors of an operation's adapter parameters, as one tuple."""
    arguments: list[str] = []
    for argument in adapters:
        parameter = argument.parameter
        assert parameter is not None
        assert parameter.plan is not None
        entries = [f"name={stable_repr(argument.name)}", f"plan={parameter_plan(module.local, parameter.plan)}"]
        if parameter.type is not None:
            entries.append(f"adapter={_adapter(module, parameter.type)}")
        if (value := _default_value(module, parameter.default)) is not None:
            entries.append(f"default={value}")
        arguments.append(call_text(module.local("_runtime.server.requests", "ParameterArgument"), entries))
    return tuple_display(arguments)


def _json_part(module: Module, part: JsonPartSpec) -> str:
    """Return the JsonPart constructor of one multipart member, with the adapter of its field, value, or items."""
    repeated = ", repeated=True" if part.repeated else ""
    untyped = ", untyped=True" if part.untyped else ""
    adapter = (
        _adapter(module, part.type)
        if (field := part.field) is None
        else (
            f"{module.local('_runtime.server.requests', 'field_adapter')}({module.annotation(field[0])}, "
            f"{stable_repr(field[1])})"
        )
    )
    return (
        f"{module.local('_runtime.server.requests', 'JsonPart')}({stable_repr(part.name)}, "
        f"{adapter}{repeated}{untyped})"
    )


def _file_part(module: Module, part: FilePartSpec) -> str:
    """Return the FilePart constructor of one multipart member holding files, whose parts are read as their octets."""
    repeated = (keyword_argument("repeated", "True"),) if part.repeated else ()
    return call_text(module.local("_runtime.server.requests", "FilePart"), (stable_repr(part.name), *repeated))


def _body_media(module: Module, body: BodySpec) -> str:
    """Return the BodyMedia constructors of an adapter body, as one tuple."""
    media: list[str] = []
    for item in body.media:
        entries = [f"media_type={stable_repr(item.media_type)}", f"kind={stable_repr(item.kind)}"]
        if (value := _checked(item)) is not None:
            entries.append(f"adapter={_adapter(module, value)}")
        if fields := item.fields:
            entries.append(f"fields={tuple_display(member_plan(module.local, plan) for plan in fields)}")
        if parts := item.json_parts:
            entries.append(f"json_parts={tuple_display(_json_part(module, part) for part in parts)}")
        if files := item.file_parts:
            entries.append(f"file_parts={tuple_display(_file_part(module, part) for part in files)}")
        if (additional := item.additional) is not None:
            match additional:
                case JsonPartSpec():
                    plan = _json_part(module, additional)
                case FilePartSpec():
                    plan = _file_part(module, additional)
                case _:
                    plan = member_plan(module.local, additional)
            entries.append(f"additional={plan}")
        if (checked := item.checked) is not None:
            type_adapter = module.name("pydantic", "TypeAdapter")
            entries.append(f"checked={type_adapter}({subscript_text('dict', ('str', module.annotation(checked)))})")
        if encoded := item.encoded:
            entries.append(f"encoded={tuple_display(parameter_plan(module.local, plan) for plan in encoded)}")
        media.append(call_text(module.local("_runtime.server.requests", "BodyMedia"), entries))
    return tuple_display(media)


def _registration(module: Module, spec: OperationSpec) -> Registration:
    contract = spec.contract
    primary = spec.primary
    model = response_class = ""
    if (
        primary is not None
        and primary.decision.transport == "fastapi_native"
        and primary.media is not None
        and primary.media.use is not None
    ):
        assert primary.media.use.type is not None
        model = module.annotation(primary.media.use.type)
    else:
        response_class = module.name("fastapi.responses", "Response")
    keywords: list[Keyword] = []
    if contract.explicit_operation_id and isinstance(operation_id := fact(contract, "operationId"), str):
        keywords.append(Keyword("operation_id", stable_repr(operation_id)))
    if found := tags(contract):
        keywords.append(Keyword("tags", list_display(map(stable_repr, found))))
    keywords.extend(
        Keyword(name, stable_repr(value))
        for name in ("summary", "description")
        if isinstance(value := fact(contract, name), str)
    )
    if fact(contract, "deprecated") is True:
        keywords.append(Keyword("deprecated", "True"))
    if isinstance(description := _response_description(spec), str):
        keywords.append(Keyword("response_description", stable_repr(description)))
    if names := {
        argument.native.alias: argument.wire_name
        for argument in spec.arguments
        if argument.location == "path" and argument.native is not None and argument.native.alias != argument.wire_name
    }:
        wire_named = module.local("_runtime.server.application", "wire_named")
        keywords.append(Keyword("route_class_override", f"{wire_named}({stable_repr(names)})"))
    return Registration(
        name=stable_repr(spec.python_name),
        path=stable_repr(spec.route.route_path),
        methods=f"[{stable_repr(contract.method.upper())}]",
        status_code=str(spec.registration_status),
        response_model=model,
        response_class=response_class,
        keywords=tuple(keywords),
    )


def _response_description(spec: OperationSpec) -> object:
    if (primary := spec.primary) is not None:
        return fact(primary.response.declaration, "description")
    responses = {response.status: response for response in spec.responses}
    represented = responses.get(range_key(spec.registration_status))
    return None if represented is None else fact(represented.declaration, "description")


def _value(spec: OperationSpec, argument: Argument, record: str) -> str:
    if argument.kind == "adapter":
        return f"{record}.{argument.name}"
    if argument.kind == "media_type":
        return "body[0]"
    if argument.kind == "body" and spec.body is not None and len(spec.body.media) > 1:
        return "body[1]"
    return argument.name


def _raw_path(module: Module, spec: OperationSpec, adapters: list[Argument]) -> str:
    if not (wanted := {item.wire_name for item in adapters if item.location == "path" and item.wire_name is not None}):
        return ""
    names = f"frozenset({set_display(map(stable_repr, sorted(wanted)))})"
    return (
        f"{module.local('_runtime.server.requests', 'RawPath')}(template={stable_repr(spec.route.path)}, names={names})"
    )


def _settings(*, secured: bool, dependencies: bool = True) -> tuple[str, ...]:
    settings = _SETTINGS if dependencies else _SETTINGS[1:]
    return ("authorize", *settings) if secured else settings


def _services_type(module: Module, name: str, groups: Sequence[GroupSpec]) -> dict[str, object]:
    """Return the template values of the TypedDict of a module's services: its name, bases, and fields.

    A package with security makes it generic in the principal type, which the secured groups' Protocols take.
    """
    bases = module.name("typing", "TypedDict")
    if any(group.secured for group in groups):
        principal = module.local("_runtime.server.security", "PrincipalT")
        bases = f"{bases}, {subscript_text(module.name('typing', 'Generic'), (principal,))}"
    return {
        "services_name": name,
        "services_bases": bases,
        "services_fields": [Parameter(group.stem, _service(module, group)) for group in groups],
    }


def _wiring(module: Module, services: str, *, secured: bool) -> str:
    wiring = module.local("_runtime.server.application", "Wiring")
    if not secured:
        return subscript_text(wiring, (services, "object"))
    principal = module.local("_runtime.server.security", "PrincipalT")
    return subscript_text(wiring, (subscript_text(services, (principal,)), principal))


def _principal_type(module: Module, spec: OperationSpec) -> str:
    """Return the type of the principal an operation's handler receives, with None when it accepts no credentials."""
    return _optional_principal(module, spec, module.local("_runtime.server.security", "PrincipalT"))


def _optional_principal(module: Module, spec: OperationSpec, principal: str) -> str:
    """Return the principal type with None added when the operation accepts no credentials (the one decision)."""
    return module.optional(principal) if spec.security is not None and spec.security.anonymous else principal


def _builder(
    module: Module,
    name: str,
    returns: str,
    groups: Iterable[GroupSpec],
    *extra: Parameter,
    secured: bool,
    dependencies: bool = True,
) -> Builder:
    contract = module.local("_generated.contract", "OperationDependencies")
    parameters = (
        *(Parameter(group.stem, _service(module, group)) for group in groups),
        *((_security(module),) if secured else ()),
        *((Parameter("dependencies", _dependency_sequence(module), "()"),) if dependencies else ()),
        Parameter("operation_dependencies", module.optional(contract), "None"),
        Parameter("prefix", "str", '""'),
        *extra,
    )
    return Builder(name, parameters, returns)


def _service(module: Module, group: GroupSpec) -> str:
    service = module.local("services", group.service)
    return (
        subscript_text(service, (module.local("_runtime.server.security", "PrincipalT"),)) if group.secured else service
    )


def _security(module: Module) -> Parameter:
    principal = module.local("_runtime.server.security", "PrincipalT")
    authorizers = (
        module.local("_runtime.server.security", "Authorize"),
        module.local("_runtime.server.security", "AsyncAuthorize"),
    )
    return Parameter("authorize", _chain(module, [subscript_text(item, (principal,)) for item in authorizers]))


def _dependency_sequence(module: Module) -> str:
    return subscript_text(module.name("collections.abc", "Sequence"), (f"{module.name('fastapi', 'params')}.Depends",))


def _credential_type(module: Module, scheme: SchemeSpec) -> str:
    """Return the type of the credential a scheme's FastAPI dependency returns."""
    match scheme.kind:
        case "basic":
            return module.optional(module.name("fastapi.security", "HTTPBasicCredentials"))
        case "bearer" | "digest":
            return module.optional(module.name("fastapi.security", "HTTPAuthorizationCredentials"))
        case "custom":
            return "object"
        case _:
            pass
    return module.optional("str")


def _scheme(module: Module, scheme: SchemeSpec, name: str) -> Scheme:
    """Return the module-level dependency of one scheme: a FastAPI security class, or a function to override."""
    if scheme.kind == "custom":
        return Scheme(name, escape_docstring(scheme.name) or "", "", ())
    facts = dict(scheme.declaration.facts)
    keywords: list[Keyword] = []
    runtime = _API_KEY_CLASSES.get(str(scheme.location)) if scheme.kind == "api_key" else _RUNTIME_CLASSES[scheme.kind]
    if scheme.kind == "api_key":
        keywords.append(Keyword("name", stable_repr(scheme.parameter)))
    if runtime is None:
        cls = module.name("fastapi.security", "APIKeyQuery")
    else:
        cls = module.local("_runtime.server.security", runtime)
    keywords.extend(
        Keyword(keyword, stable_repr(value))
        for keyword in _SCHEME_FACTS.get(scheme.kind, ("description",))
        if (fact_value := facts.get(keyword)) is not None and (value := json_value(fact_value)) is not None
    )
    keywords.extend((Keyword("scheme_name", stable_repr(scheme.name)), Keyword("auto_error", "False")))
    return Scheme(name, scheme.name, cls, tuple(keywords))
