"""Implement DefaultService of flags.services; flags.main imports Default from this module.

datamodel-code-generator wrote this module once, with a stub for each method, and never overwrites it. Generating the
server again updates the Protocol, so type checkers point at the methods to change.
"""

from __future__ import annotations

import flags_models
from fastapi.responses import Response
from flags import HTTPResult
from flags.services import DefaultService
from typing_extensions import override as override_1


class Default(DefaultService):
    """Implement the default operations."""

    @override_1
    def override(
        self,
        *,
        id: str,
    ) -> None | HTTPResult[None] | Response:
        """
        Handle POST /flags/{id}/override.
        """
        raise NotImplementedError

    @override_1
    def list_flags(
        self,
    ) -> (
        flags_models.FlagsGetResponse
        | HTTPResult[flags_models.FlagsGetResponse]
        | Response
    ):
        """
        Handle GET /flags.
        """
        raise NotImplementedError
