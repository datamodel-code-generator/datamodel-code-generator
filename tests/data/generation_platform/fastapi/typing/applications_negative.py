"""Connections to the generated secured server that type checkers must reject: one error on each line marked error."""

from __future__ import annotations

from applications import Admin, Pets, Public, Default, User, authorize, store
from fastapi import FastAPI
from secured_models import PetsGetResponse
from typing_extensions import override

from secured import Authorize, OperationDependencies, RequirementSets, create_app
from secured.services import PetsService, DefaultService


def authorize_text(requirement_sets: RequirementSets) -> str:
    return str(requirement_sets)


class Counted(PetsService[User]):
    @override
    def list_pets(self, *, principal: User) -> int:  # error
        return len(principal.name)


class Required(DefaultService[User]):
    @override
    async def get_maybe(self, *, principal: User, principal_1: str | None) -> None:  # error
        del principal, principal_1


class Blocking(DefaultService[User]):
    @override
    def get_maybe(self, *, principal: User | None, principal_1: str | None) -> None:  # error
        del principal, principal_1


class Hurried(DefaultService[User]):
    @override
    async def put_pet(self, *, principal: User, petId: int) -> None:  # error
        del principal, petId


class Anonymous(DefaultService[User]):
    @override
    def put_pet(self, *, principal: User) -> None:  # error
        del principal


class Admins(PetsService[Admin]):
    @override
    def list_pets(self, *, principal: Admin) -> PetsGetResponse:
        return store[principal.name]


class Incomplete(PetsService[User]):
    pass


class Wrong:
    def list_pets(self, *, principal: User) -> int:
        return len(principal.name)


dependencies: OperationDependencies = {"nope": []}  # error
reference_key: OperationDependencies = {"/paths/~1pets/get": []}  # error
narrow: Authorize[str] = authorize_text  # error
incomplete = Incomplete()  # error
structural: PetsService[User] = Wrong()  # error
admins: FastAPI = create_app(pets=Admins(), public=Public(), default=Default(), authorize=authorize)  # error
create_app(public=Public(), default=Default(), authorize=authorize)  # error
create_app(pets=Pets(), public=Public(), default=Default())  # error
