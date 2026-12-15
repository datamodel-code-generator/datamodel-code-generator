"""Plan what the client and the server decide alike for each operation; each difference is a `TargetPolicy` row.

The targets keep their own scopes and forms, such as the client's resources and the server's router groups.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final, TypeVar

from datamodel_code_generator._api_types import APIGenerationError, Diagnostic, OperationRef
from datamodel_code_generator._openapi_wire_plan import declared_media
from datamodel_code_generator._runtime.model_codecs.media import bodyless
from datamodel_code_generator._target_contract import (
    LiteralSequence,
    exact_status,
    fact,
    label,
    literal_text,
    operation_literal,
    parameter_location,
    scalar_fact,
)
from datamodel_code_generator._target_naming import NameScope, explicit_name, operation_basis, path_placeholders
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence

    from datamodel_code_generator._api_generation import TargetRequest
    from datamodel_code_generator._api_types import DiagnosticStage, OperationSelector
    from datamodel_code_generator._openapi_features import ClientFeature
    from datamodel_code_generator._openapi_wire_plan import CodecDiagnostic, CodecReason
    from datamodel_code_generator._runtime.model_codecs.media import MediaKind
    from datamodel_code_generator._target_contract import (
        DeclarationId,
        OperationContract,
        OperationId,
        SourceDocumentId,
        SourceLocation,
        TypeUseBinding,
        TypeUseId,
        TypeView,
        WireDeclaration,
    )
    from datamodel_code_generator._target_naming import Candidate, TargetNames
    from datamodel_code_generator._target_types import TypeTables

SettingT = TypeVar("SettingT")

_CLIENT_CONFIG_CODES: Final = frozenset({"E_CONFIG_VALUE", "E_CONFIG_CONFLICT", "E_OPERATION_REF"})


@dataclass(frozen=True, slots=True, kw_only=True)
class TargetPolicy:
    """The rules the client and the server apply differently today, one row each.

    `stage` is the stage a planning diagnostic's code reports at; `duplicate_setting` the code and message, by the
    option and the quoted operation key, of two settings of one option that select one operation; `path_code` the
    code of a path placeholder without a path parameter and of a path parameter without a placeholder, and
    `placeholder_label` whether the first names its operation; `media_code` the code of a media key that no
    Content-Type header carries; `name_code` the code of an explicit name that its scope already holds; `verb` the
    word an operation's docstring names its route after.
    """

    stage: Callable[[str], DiagnosticStage]
    duplicate_setting: tuple[str, str]
    path_code: str
    placeholder_label: bool
    media_code: str
    name_code: str
    verb: str

    def problem(
        self,
        code: str,
        message: str,
        source: SourceLocation | None = None,
        option_path: str | None = None,
        *,
        operation: OperationContract | None = None,
        feature: ClientFeature | None = None,
    ) -> Diagnostic:
        """Return one planning error at its stage.

        `operation` names the operation whose own declarations cause it, and `feature` the OpenAPI feature it uses.
        """
        return Diagnostic(
            code=code,
            severity="error",
            stage=self.stage(code),
            message=message,
            source_pointer=None if source is None else source.pointer,
            operation=None if operation is None else operation_ref(operation.id),
            option_path=option_path,
            feature=feature,
        )


CLIENT: Final = TargetPolicy(
    stage=lambda code: "config" if code in _CLIENT_CONFIG_CODES else "target",
    duplicate_setting=("E_CONFIG_CONFLICT", "Two settings name {key}"),
    path_code="E_METADATA_REQUIRED",
    placeholder_label=True,
    media_code="E_METADATA_REQUIRED",
    name_code="E_NAME_COLLISION",
    verb="Call",
)
SERVER: Final = TargetPolicy(
    stage=lambda code: "config" if code.startswith("E_") else "binding" if code.startswith("MC_") else "target",
    duplicate_setting=("E_CONFIG_VALUE", "The {option} setting names {key} twice"),
    path_code="F_ROUTE_INVALID",
    placeholder_label=False,
    media_code="F_MEDIA_UNSUPPORTED",
    name_code="F_NAME_CONFLICT",
    verb="Handle",
)


class PlanError(Exception):
    """Report every failure of one planning phase."""

    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        """Keep the ordered diagnostics."""
        super().__init__(diagnostics[0].message)
        self.diagnostics = tuple(diagnostics)


def raise_planned(problems: list[Diagnostic]) -> None:
    """Stop a planning phase that reported any failure, with every failure in order."""
    if problems:
        raise PlanError(problems)


@dataclass(frozen=True, slots=True)
class Refusal:
    """Why a target cannot plan a type use: its diagnostic code and message."""

    code: CodecReason
    message: str


UNSPELLABLE: Final = Refusal(
    "BND_TYPE_EXPRESSION_UNSUPPORTED", "The use's final type has no expression a generated module can import"
)
"""The refusal of a use whose final type no generated module can import."""


def native_type(use: TypeUseBinding) -> TypeView | Refusal:
    """Return the native type the model generator gave a use, or the refusal of a use it gave none."""
    if use.state == "bound" and use.type is not None:
        return use.type
    code = "BND_MODEL_SCOPE_REQUIRED" if use.state == "not_generated" else use.reason or "MC_BINDING_MISSING"
    return Refusal(code, "The use has no generated native type")


def operation_ref(operation: OperationId) -> OperationRef:
    """Return the reference that selects a root operation: the pointer of its use site in the root document."""
    return OperationRef(pointer=operation.use_site.pointer)


def binding_problem(
    code: str,
    message: str,
    source: SourceLocation,
    operation: OperationId | None = None,
    feature: ClientFeature | None = None,
) -> Diagnostic:
    """Return one error at the binding stage, whatever stage a target's policy reports its code at.

    `operation` names the operation whose own declarations cause it, and `feature` the OpenAPI feature it uses.
    """
    return Diagnostic(
        code=code,
        severity="error",
        stage="binding",
        message=message,
        source_pointer=source.pointer,
        operation=None if operation is None else operation_ref(operation),
        feature=feature,
    )


def raise_selected(diagnostics: Iterable[CodecDiagnostic], selected: Iterable[OperationId]) -> None:
    """Refuse, at the binding stage, the codec diagnostics of the whole document and of the selected operations.

    A diagnostic of a request body's type use names the media it refuses.
    """
    operations = {None, *selected}
    if problems := tuple(
        replace(
            binding_problem(item.code, item.message, item.source, item.operation, item.feature),
            media=next((use.media for use in item.uses if use.role.startswith("request")), None),
        )
        for item in diagnostics
        if item.operation in operations
    ):
        raise APIGenerationError(problems)


def described(operation: OperationContract) -> str:
    """Return the summary and description an operation declares, each stripped, without empty ones, a blank line apart.

    Docstrings show it, as the models document their schemas, when `--use-schema-description` is set.
    """
    texts = (fact(operation, name) for name in ("summary", "description"))
    return "\n\n".join(text.strip() for text in texts if isinstance(text, str) and text.strip())


def operation_docstring(
    operation: OperationContract, *, schema: bool, verb: str, description: str | None = None
) -> str:
    """Return the text of an operation's docstring: its head (`operation_head`), else its route after `verb`."""
    return operation_head(operation, schema=schema, description=description) or f"{verb} {label(operation)}."


def operation_head(operation: OperationContract, *, schema: bool, description: str | None = None) -> str:
    """Return the head of an operation's docstring, or "" where the docstring names the route instead.

    The head is the operation's configured `description`, else, with `schema` as `--use-schema-description` sets it,
    its summary and description (`described`).
    """
    return description or (schema and described(operation)) or ""


def parameter_notes(declaration: WireDeclaration, use: TypeUseBinding | None) -> tuple[str | None, bool]:
    """Return a parameter's description, its own or else its schema's, and whether it or its schema deprecates it."""
    keywords = () if use is None or use.schema is None else use.keywords
    own, schema = fact(declaration, "description"), scalar_fact(keywords, "description")
    description = own if isinstance(own, str) else schema if isinstance(schema, str) else None
    return description, fact(declaration, "deprecated") is True or scalar_fact(keywords, "deprecated") is True


def response_bodyless(operation: OperationContract, key: str) -> bool:
    """Return whether a response of an operation never carries content: by its method, then by its response key.

    A response key (`response_key`) is bodyless when it names a 1XX, 204, 205 or 304 status or is the range 1XX. Any
    other range, and `default`, hold statuses with content, which only HEAD leaves bodyless.
    """
    head = operation.method == "head"
    if (status := exact_status(key)) is not None:
        return bodyless(status, head=head)
    return head or key == "1XX"


def first_use(uses: Mapping[TypeUseId, TypeUseBinding], ids: Iterable[TypeUseId]) -> TypeUseBinding | None:
    """Return the first type use of a declaration that the batch binds."""
    return next((uses[use] for use in ids if use in uses), None)


def declared_in(declaration: DeclarationId, document: SourceDocumentId) -> bool:
    """Return whether a document declares a declaration itself, rather than referencing it in another document.

    A name claimed for such a declaration is the document's own, which the primary-first naming claims first.
    """
    return declaration.location.document == document


def local(operation: OperationContract) -> bool:
    """Return whether the document that names the operation's path item declares the operation itself."""
    return declared_in(operation.declaration, operation.id.use_site.document)


def declared_by(declaration: WireDeclaration, operation: OperationContract) -> bool:
    """Return whether the document that names an operation's path item declares one of its declarations."""
    return declared_in(declaration.declaration, operation.id.use_site.document)


def declared_media_type(
    policy: TargetPolicy, operation: OperationContract, declaration: WireDeclaration, problems: list[Diagnostic]
) -> str:
    """Return a media declaration's normalized type, reporting a key that no Content-Type header carries."""
    media_type, problem = declared_media(declaration.name or "")
    if problem is not None:
        message = f"The media type {stable_repr(declaration.name)} of {label(operation)} {problem}"
        problems.append(policy.problem(policy.media_code, message, declaration.use_site, operation=operation))
    return media_type


def json_null(
    kind: MediaKind,
    use: TypeUseBinding | None,
    tables: TypeTables,
) -> bool:
    """Return whether a body or response of a media kind sends None as JSON null: JSON whose type takes null."""
    return kind == "json" and tables.takes_null(None if use is None else use.type)


def coded_use(kind: MediaKind, use: TypeUseBinding | None) -> TypeUseBinding | None:
    """Return the type use whose model reads and writes a body of a media kind, or None for raw unconstrained bytes.

    A binary body's model reads it only when the models constrain its bytes; a body of any other kind is read whole.
    """
    return None if use is None or (kind == "binary" and not use.checked) else use


def tags(operation: OperationContract) -> tuple[str, ...]:
    """Return an operation's tags in declaration order."""
    if not isinstance(value := operation_literal(operation, "tags"), LiteralSequence):
        return ()
    return tuple(text for item in value.items if (text := literal_text(item)) is not None)


def group_tag(operation: OperationContract) -> str | None:
    """Return the tag that groups an operation: its first, or None for an operation without one."""
    return found[0] if (found := tags(operation)) else None


def derived_name(names: TargetNames, operation: OperationContract) -> str:
    """Return the snake_case name an operation derives from its operationId, or from its method and path."""
    basis = operation_basis(operation.method, operation.path, operation.operation_id, names.python_version)
    return names.function(basis)


def type_names(names: TargetNames, items: Iterable[tuple[str, OperationContract, tuple[str, ...]]]) -> list[str]:
    """Claim the PascalCase type name of each named operation in its scopes, as model classes are told apart."""
    return names.claim(
        NameScope(), [(names.pascal(name), local(operation), scopes) for name, operation, scopes in items], camel=True
    )


def claim(
    names: TargetNames,
    scope: NameScope,
    items: Sequence[str | Candidate],
    reserved: Iterable[str] = (),
    refused: Container[str] = (),
) -> tuple[list[str], list[str]]:
    """Name each item: an explicit name, taken first in order, or a derived one, claimed in order after `reserved`.

    Also return, sorted, each explicit name that the scope or an earlier explicit name already holds, which the
    target reports once. An explicit name in `refused`, which the target reports itself, is not taken.
    """
    held = sorted({item for item in items if isinstance(item, str) and item not in refused and not scope.take(item)})
    for name in reserved:
        scope.take(name)
    claimed = iter(names.claim(scope, [item for item in items if not isinstance(item, str)]))
    return [item if isinstance(item, str) else next(claimed) for item in items], held


def argument_names(
    policy: TargetPolicy,
    names: TargetNames,
    operation: OperationContract,
    arguments: Sequence[tuple[str, str | None, bool]],
    scopes: tuple[str, ...],
    *,
    held: Iterable[str] = (),
    reserved: Iterable[str],
    refused: Container[str] = (),
    problems: list[Diagnostic],
) -> list[str]:
    """Name each argument: its given name, or one claimed in order after its wire name as a model field's.

    Each argument is its wire name, its given name or None, and whether the operation's document declares it. A given
    name that the `held` names or another given name take is reported once, one in `refused` by the target itself;
    derived names keep apart from `reserved`.
    """
    python_names, taken = claim(
        names,
        NameScope(held),
        [given or (names.argument(wire_name), declared, scopes) for wire_name, given, declared in arguments],
        reserved,
        refused,
    )
    head = f"The arguments of {label(operation)} take"
    problems.extend(
        policy.problem(policy.name_code, f"{head} {stable_repr(name)} twice", operation.id.use_site) for name in taken
    )
    return python_names


def alias(
    policy: TargetPolicy,
    names: TargetNames,
    operation: OperationContract,
    location: str,
    wire_name: str,
    *,
    source: SourceLocation,
    problems: list[Diagnostic],
) -> str | None:
    """Return the `--aliases` entry naming a parameter's argument, reporting one that is no identifier."""
    if (found := names.alias(wire_name)) is not None and not explicit_name(found, names.python_version):
        message = (
            f"The --aliases entry {stable_repr(found)} of the {location} parameter {stable_repr(wire_name)} of "
            f"{label(operation)} is not an identifier"
        )
        problems.append(policy.problem("E_CONFIG_VALUE", message, source))
    return found


def resolve_settings(
    policy: TargetPolicy,
    request: TargetRequest,
    entries: Iterable[tuple[str, str, OperationSelector, SettingT]],
    problems: list[Diagnostic],
) -> dict[str, SettingT]:
    """Resolve the operation selector of each setting to its operation key, reporting one no operation answers.

    Each entry is the setting's subject and option path as messages name them, its selector, and its value.
    """
    resolved: dict[str, SettingT] = {}
    code, duplicate = policy.duplicate_setting
    for subject, option, selector, value in entries:
        reference = OperationRef(pointer=selector) if isinstance(selector, str) else selector
        if (operation := request.resolve(reference)) is None:
            from datamodel_code_generator._target_documents import named_document  # noqa: PLC0415

            named = named_document(reference.document, reference.document)
            message = f"The {subject} {stable_repr(reference.pointer)}{named} {request.unresolved}"
            problems.append(policy.problem("E_OPERATION_REF", message, option_path=option))
        elif (key := operation.id.use_site.pointer) in resolved:
            problems.append(
                policy.problem(code, duplicate.format(option=option, key=stable_repr(key)), option_path=option)
            )
        else:
            resolved[key] = value
    return resolved


def placeholder_problems(
    policy: TargetPolicy, operation: OperationContract, placeholders: Iterable[str], declared: Container[str]
) -> Iterator[Diagnostic]:
    """Yield each path placeholder no declared path parameter fills, then each path parameter no placeholder names."""
    named = f" of {label(operation)}" if policy.placeholder_label else ""
    for placeholder in dict.fromkeys(placeholders):
        if placeholder not in declared:
            message = f"The path placeholder {stable_repr(placeholder)}{named} has no path parameter"
            yield policy.problem(policy.path_code, message, operation.id.use_site, operation=operation)
    template = path_placeholders(operation.path)
    for declaration in operation.parameters:
        if parameter_location(declaration) == "path" and declaration.name not in template:
            message = (
                f"The path parameter {stable_repr(declaration.name)} of {label(operation)} names no path placeholder"
            )
            yield policy.problem(policy.path_code, message, declaration.use_site, operation=operation)
