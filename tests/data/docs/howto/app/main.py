from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPAuthorizationCredentials

from app.models import Photo, PhotoCaption, PhotoUpload, Problem
from app.server import (
    Credentials,
    HTTPResult,
    RequirementSets,
    build_router,
    serve_source_openapi,
    validation_error_handler,
)
from app.server.services import PhotosService

USERS = {"secret-token": "alice"}


def authorize(requirement_sets: RequirementSets, credentials: Credentials) -> str:
    bearer = credentials["bearer"]
    if isinstance(bearer, HTTPAuthorizationCredentials) and (user := USERS.get(bearer.credentials)):
        return user
    raise HTTPException(403, "Unknown token")


class PhotoStore:
    def __init__(self) -> None:
        self.photos: dict[tuple[str, int], Photo] = {}


class Photos(PhotosService[str]):
    def __init__(self, store: PhotoStore) -> None:
        self.store = store

    async def upload_photo(self, *, principal: str, tenant: str, pet_id: int, body: PhotoUpload) -> Photo:
        photo = Photo(pet_id=pet_id, size=len(body.file), owner=principal, caption=body.caption)
        self.store.photos[tenant, pet_id] = photo
        return photo

    def get_photo(self, *, tenant: str, pet_id: int) -> Photo:
        if (photo := self.store.photos.get((tenant, pet_id))) is None:
            raise HTTPException(404, f"Pet {pet_id} has no photo")
        return photo

    def describe_photo(
        self, *, principal: str, tenant: str, pet_id: int, body: PhotoCaption
    ) -> Photo | HTTPResult[Problem]:
        if (photo := self.store.photos.get((tenant, pet_id))) is None:
            return HTTPResult(404, Problem(type="about:blank", status=404, detail=f"Pet {pet_id} has no photo"))
        photo.caption = body.caption
        return photo


app = FastAPI()
app.include_router(build_router(photos=Photos(PhotoStore()), authorize=authorize))
app.add_exception_handler(RequestValidationError, validation_error_handler)
serve_source_openapi(app)
