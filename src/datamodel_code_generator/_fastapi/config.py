"""FastAPI server target settings."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Final, Literal, TypeAlias

from typing_extensions import TypeIs

from datamodel_code_generator._api_types import OperationRef
from datamodel_code_generator._runtime.model_codecs.media import STATUSES
from datamodel_code_generator._target_config import (
    TargetConfig,
    _diagnostic,
)
from datamodel_code_generator._target_contract import parameter_name_key
from datamodel_code_generator._target_naming import explicit_name
from datamodel_code_generator._target_unicode import is_dotted_python_name, is_nfkc
from datamodel_code_generator.enums import ServerBodyMode, ServerHandlerMode
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from datamodel_code_generator._api_types import Diagnostic, OperationSelector
    from datamodel_code_generator._format_types import PythonVersion

Layout: TypeAlias = Literal["routers", "single"]
HandlerMode: TypeAlias = Literal["sync", "async"]
BodyMode: TypeAlias = Literal["typed", "request"]

RESERVED: Final = frozenset({"self", "request", "principal", "body", "media_type"})
_HANDLER_MODES: Final = frozenset(mode.value for mode in ServerHandlerMode)
_BODY_MODES: Final = frozenset(mode.value for mode in ServerBodyMode)


@dataclass(frozen=True, slots=True, kw_only=True)
class ResponseChoice:
    """Name the declared response a bare handler return value takes."""

    status_code: int
    media_type: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class FastAPIConfig(TargetConfig):
    """Settings of one FastAPI server target; model settings stay in the model configuration."""

    _option_prefix: ClassVar[str | None] = "server"
    _serves_source: ClassVar[bool] = True

    layout: Layout = "routers"
    handler_mode: HandlerMode = "sync"
    handler_modes: Mapping[OperationSelector, HandlerMode] = field(default_factory=lambda: MappingProxyType({}))
    include_request: bool = False
    body_mode: BodyMode = "typed"
    body_modes: Mapping[OperationSelector, BodyMode] = field(default_factory=lambda: MappingProxyType({}))
    primary_responses: Mapping[OperationSelector, ResponseChoice] = field(default_factory=lambda: MappingProxyType({}))
    operation_names: Mapping[OperationSelector, str] = field(default_factory=lambda: MappingProxyType({}))
    router_names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    dependency_arguments: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: MappingProxyType({}))
    parameter_names: Mapping[OperationSelector, Mapping[str, str]] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        for name in ("handler_modes", "body_modes", "primary_responses", "operation_names", "router_names"):
            object.__setattr__(self, name, _frozen(getattr(self, name)))
        for name in ("parameter_names", "dependency_arguments"):
            nested = {key: _frozen(value) for key, value in getattr(self, name).items()}
            object.__setattr__(self, name, MappingProxyType(nested))
        TargetConfig.__post_init__(self)

    def _problems(self, target_python_version: PythonVersion) -> Iterator[Diagnostic]:
        yield from TargetConfig._problems(self, target_python_version)  # noqa: SLF001
        yield from _selector_problems(self.handler_modes, "handler_modes", lambda value: value in _HANDLER_MODES)
        yield from _selector_problems(self.body_modes, "body_modes", lambda value: value in _BODY_MODES)
        yield from _selector_problems(self.primary_responses, "primary_responses", _response_choice)
        yield from _selector_problems(
            self.operation_names, "operation_names", lambda value: explicit_name(value, target_python_version)
        )
        yield from _selector_problems(
            self.parameter_names, "parameter_names", lambda value: _names(value, target_python_version, _parameter_key)
        )
        if not _names(self.router_names, target_python_version):
            yield _diagnostic("E_CONFIG_VALUE", "router_names", "router_names must map group keys to identifiers")
        for key, arguments in self.dependency_arguments.items():
            for name, path in arguments.items():
                dotted = "." in path and is_nfkc(path, target_python_version)
                if name in RESERVED or not explicit_name(name, target_python_version):
                    reserved = ", ".join(sorted(RESERVED))
                    rule = f"name an argument: use an NFKC identifier without a leading __, other than {reserved}"
                elif not (dotted and is_dotted_python_name(path, target_python_version)):
                    rule = f"take {stable_repr(path)}: give a dotted path in NFKC form such as app.deps.SessionDep"
                else:
                    continue
                message = f"dependency_arguments[{stable_repr(key)}][{stable_repr(name)}] cannot {rule}"
                yield _diagnostic("E_CONFIG_VALUE", "dependency_arguments", message)


def _is_mapping(value: object) -> TypeIs[Mapping[object, object]]:
    return isinstance(value, Mapping)


def _frozen(value: object) -> object:
    return MappingProxyType(dict(value)) if _is_mapping(value) else value


def _names(value: object, target_python_version: PythonVersion, valid_key: Callable[[str], bool] | None = None) -> bool:
    """Return whether a value maps string keys, which `valid_key` accepts when given, to explicit names."""
    return _is_mapping(value) and all(
        isinstance(key, str) and (valid_key is None or valid_key(key)) and explicit_name(name, target_python_version)
        for key, name in value.items()
    )


def _parameter_key(key: str) -> bool:
    return parameter_name_key(key) is not None


def _response_choice(value: object) -> bool:
    return (
        isinstance(value, ResponseChoice)
        and type(value.status_code) is int
        and value.status_code in STATUSES
        and _optional_text(value.media_type)
    )


def _optional_text(value: object) -> bool:
    return value is None or isinstance(value, str)


def _selector_problems(
    value: Mapping[OperationSelector, object], name: str, valid: Callable[[object], bool]
) -> Iterator[Diagnostic]:
    for key, item in value.items():
        if not isinstance(key, (str, OperationRef)) or not valid(item):
            yield _diagnostic("E_CONFIG_VALUE", name, f"{name} has an invalid entry")
            return
