"""The request positions that carry credentials: the credential headers and the positions of declared schemes.

The client core reads the optional security modules, copied only with schemes, through the contracts declared here
for type checkers alone, so this module never imports HTTPX2 at run time and the generator may import it.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import TYPE_CHECKING, Final

from ..model_codecs.parameters import parameter_key

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Collection, Generator, Hashable, Mapping
    from typing import Any, Protocol, TypeAlias, TypeVar

    import httpx2

    from .urls import Origin

    class CredentialPosition(Hashable, Protocol):
        """Where a declared security scheme places its credential, hashable as the caches key on it.

        A scheme that cannot place one has no location.
        """

        @property
        def location(self) -> str | None:
            """Return `header`, `query`, or `cookie`, or None."""
            ...

        @property
        def wire_name(self) -> str:
            """Return the header, query, or cookie name."""
            ...

    class PlacedPosition(Protocol):
        """Where a usable scheme of a security requirement places its credential."""

        @property
        def location(self) -> str:
            """Return `header`, `query`, or `cookie`."""
            ...

        @property
        def wire_name(self) -> str:
            """Return the header, query, or cookie name."""
            ...

    class Requirement(Protocol):
        """One usable scheme of an AND alternative."""

        @property
        def scheme(self) -> PlacedPosition:
            """Return the scheme."""
            ...

    RequirementT = TypeVar("RequirementT", bound=Requirement)
    Placement: TypeAlias = tuple[CredentialPosition, object]

    Send: TypeAlias = Callable[[httpx2.Request], httpx2.Response]
    AsyncSend: TypeAlias = Callable[[httpx2.Request], Awaitable[httpx2.Response]]

    class Credentials(Protocol):
        """The credentials a generated client was given, by scheme name, which the package's auth module places."""

        @property
        def values(self) -> Mapping[str, object]:
            """Return the credentials given, by scheme name."""
            ...

        def selected(self, binding: Any, given: Collection[tuple[str, str]] = ()) -> tuple[Placement, ...] | None:
            """Return the placements of an operation's first alternative the credentials satisfy, or None."""
            ...

        def auth(  # noqa: PLR0913
            self,
            placements: Any,
            *,
            origin: Origin | None,
            replayable: Callable[[httpx2.Request], bool],
            challenge_less: bool,
            send: Send | None = None,
            async_send: AsyncSend | None = None,
        ) -> httpx2.Auth:
            """Return the HTTPX2 Auth that places a call's credentials on its requests."""
            ...

    class SecurityAlternatives(Protocol):
        """An operation's declared security: its OR alternatives of AND requirements."""

        @property
        def alternatives(self) -> tuple[tuple[Requirement, ...], ...]:
            """Return the alternatives in their order; an empty one is anonymous."""
            ...


CREDENTIAL_HEADERS: Final = frozenset({"authorization", "proxy-authorization", "cookie", "cookie2"})
_HANDLED_BY_HTTPX2: Final = frozenset({"authorization", "cookie"})
_PLACED: Final[ContextVar[list[str]]] = ContextVar("placed_credentials")


@contextmanager
def placed_credentials() -> Generator[list[str], None, None]:
    """Collect the texts of the credentials the auth module places on the requests that the block sends."""
    placed: list[str] = []
    token = _PLACED.set(placed)
    try:
        yield placed
    finally:
        _PLACED.reset(token)


def note_placed(*texts: str) -> None:
    """Add the texts of a credential placed on a request to the block that collects them, outside one to none."""
    _PLACED.get([]).extend(filter(None, texts))


def cookie_name(pair: str) -> str:
    """Return the name of a `name=value` pair of a Cookie header, without the whitespace around it."""
    return pair.partition("=")[0].strip()


def carries(request: httpx2.Request, location: str, name: str) -> bool:
    """Return whether a request carries a value at a query, header, or cookie position."""
    match location:
        case "query":
            return name in request.url.params
        case "header":
            return name in request.headers
        case _:
            pass
    return any(cookie_name(pair) == name for value in request.headers.get_list("cookie") for pair in value.split(";"))


def unfilled(alternative: tuple[RequirementT, ...], given: Collection[tuple[str, str]]) -> tuple[RequirementT, ...]:
    """Return the requirements of an alternative whose credential positions, by `parameter_key`, are not in `given`.

    A parameter that fills a credential's position comes first: the requirement takes its value, not a credential.
    """
    return tuple(
        item for item in alternative if parameter_key(item.scheme.location, item.scheme.wire_name) not in given
    )


def positional(placements: tuple[Placement, ...]) -> bool:
    """Return whether a placement sends a credential elsewhere than in Authorization, which HTTPX2 keeps in origin."""
    return any(scheme.location != "header" or scheme.wire_name.lower() != "authorization" for scheme, _ in placements)


@lru_cache(maxsize=32)
def secret_names(schemes: tuple[CredentialPosition, ...]) -> tuple[frozenset[str], frozenset[str]]:
    """Return the lowercase header names and the query names that carry credentials in a package's requests.

    They are the credential and cookie headers and the positions of the package's declared security schemes, however
    a request came to fill them.
    """
    headers, query, _ = protected_positions(schemes)
    return CREDENTIAL_HEADERS | headers, query


@lru_cache(maxsize=32)
def protected_positions(
    schemes: tuple[CredentialPosition, ...],
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return the lowercase header names, query names, and cookie names whose credentials a followed redirect forwards.

    They are the credential headers and the positions of a package's declared security schemes, except the two headers
    HTTPX2 handles itself on every release the client supports: Authorization, which it drops from a redirect to
    another origin, and Cookie, which it replaces with the matching cookies of its jar on every redirect.
    """
    return (
        frozenset({
            *CREDENTIAL_HEADERS,
            *(scheme.wire_name.lower() for scheme in schemes if scheme.location == "header"),
        })
        - _HANDLED_BY_HTTPX2,
        frozenset(scheme.wire_name for scheme in schemes if scheme.location == "query"),
        frozenset(scheme.wire_name for scheme in schemes if scheme.location == "cookie"),
    )


def credentialed(request: httpx2.Request, schemes: tuple[CredentialPosition, ...]) -> bool:
    """Return whether a request carries a credential a followed redirect would forward to another origin."""
    headers, query, cookies = protected_positions(schemes)
    sent = request.headers
    if any(name in sent for name in headers) or (query and any(name in request.url.params for name in query)):
        return True
    return bool(cookies) and any(
        cookie_name(pair) in cookies for value in sent.get_list("cookie") for pair in value.split(";")
    )
