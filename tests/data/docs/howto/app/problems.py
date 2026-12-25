from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from app.main import Photos, PhotoStore, authorize, tenant
from app.models import Problem
from app.server import build_router, create_app, validation_error_handler


async def problem(request: Request, error: Exception) -> Response:
    headers = None
    match error:
        case HTTPException():
            status, detail, headers = error.status_code, str(error.detail), error.headers
        case RequestValidationError() if any(record["type"] == "json_invalid" for record in error.errors()):
            status, detail = 400, "Malformed JSON"
        case _:
            status, detail = 422, "The request does not match the API"
    body = Problem(type="about:blank", status=status, detail=detail)
    return Response(body.model_dump_json(by_alias=True), status, headers, "application/problem+json")


app = create_app(
    photos=Photos(PhotoStore()),
    authorize=authorize,
    dependencies=[Depends(tenant)],
    exception_handlers={HTTPException: problem, RequestValidationError: problem},
)

router = build_router(photos=Photos(PhotoStore()), authorize=authorize, dependencies=[Depends(tenant)])


async def generated_problem(request: Request, error: Exception) -> Response:
    if request.scope.get("route") in router.routes:
        return await problem(request, error)
    if isinstance(error, HTTPException):
        return await http_exception_handler(request, error)
    return await validation_error_handler(request, error)


own_app = FastAPI(exception_handlers={HTTPException: generated_problem, RequestValidationError: generated_problem})
own_app.include_router(router)


@own_app.get("/health")
def health(verbose: bool = False) -> dict[str, bool]:
    return {"ok": True, "verbose": verbose}
