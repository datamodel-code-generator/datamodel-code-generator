"""Take a JSON object body as its model or the JSON object it sends, beside the body's field arguments."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pets_models import NewPet, PetForm

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pets import AsyncClient, Client


def bodies(client: Client, pet: NewPet, form: PetForm, sent: Mapping[str, object]) -> None:
    """Give the JSON body as its model, a mapping or its fields, and the form body as its model."""
    client.default.create_pet(body=pet, media_type="application/json")
    client.default.create_pet(body=sent, media_type="application/json")
    client.default.create_pet(body={"name": "Mimi", "pet-tag": "calm"}, media_type="application/json")
    client.default.create_pet(name="Mimi", media_type="application/json")
    client.default.create_pet(body=form, media_type="application/x-www-form-urlencoded")
    client.default.replace_pet(petId=1, body=sent)
    client.default.replace_pet(petId=1)


async def bodies_async(client: AsyncClient, sent: Mapping[str, object]) -> None:
    """Give the JSON body as a mapping through the asynchronous client."""
    await client.default.create_pet(body=sent, media_type="application/json")
