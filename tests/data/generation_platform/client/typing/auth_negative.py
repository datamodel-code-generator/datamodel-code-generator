"""Reject credentials of another kind than their scheme takes, and other auth values."""

from __future__ import annotations

from typing import Literal

from pets import Client
from pets.auth import OauthClientCredentials, OauthRefreshToken, TokenSet
from pets.errors import AuthError


def wrong_credentials(provider: OauthClientCredentials) -> None:
    """Reject each mistyped credential."""
    Client(bearer=1)  # error
    Client(basic="user:password")  # error
    Client(header_key=provider)  # error
    Client(unknown="token")  # error
    TokenSet(access_token=1)  # error
    OauthRefreshToken("access", client_id="c")  # error
    OauthClientCredentials(client_id="c")  # error
    Client(auth="token")  # error
    AuthError(reason="expired")  # error


class Describer(AuthError):
    """Override a method of the error without marking it."""

    def __str__(self) -> str:  # error
        return "described"


class Loose:
    """Hold a writable attribute."""

    label: str = ""


class Narrow(Loose):
    """Narrow the writable attribute of its base."""

    label: Literal["narrow"] = "narrow"  # error


def assign_reason(error: AuthError) -> None:
    """Reject an assignment to the read-only reason."""
    error.reason = "timeout"  # error
