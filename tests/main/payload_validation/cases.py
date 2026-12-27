"""Discover runnable schema-derived payload validation cases."""

from __future__ import annotations

import atexit
import json
import os
import pickle
import shutil
import tempfile
import time
import uuid
from contextlib import ExitStack, suppress
from copy import deepcopy
from itertools import starmap
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeAlias

from datamodel_code_generator import load_yaml
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH

from .constants import (
    EXCLUDED_CASES,
    EXCLUDED_FILES,
    JSON_SCHEMA_KEYS,
    PAYLOAD_BACKEND_EXTRA_ARGS_BY_CASE_ID,
    PAYLOAD_CLASS_NAME,
    SCHEMA_FILE_SUFFIXES,
)
from .models import SchemaCase
from .schema import (
    _apply_component_discriminator_payload_constraints,
    _apply_every_discriminator_payload_constraints,
    _has_unresolved_internal_ref,
    _normalize_schema_dialect,
    _openapi_components,
    _referenced_openapi_components,
    _schema_exclusion_reason,
    _to_json_schema,
    _to_json_schema_map,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    CandidateFile = tuple[Path, Callable[[Path], Iterator["Candidate"]]]
    SCHEMA_CASES: list[SchemaCase]


def _load_mapping(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if path.suffix == ".json" else load_yaml(text)
    if not isinstance(data, dict):
        msg = f"{path} did not contain an object"
        raise TypeError(msg)
    return data


def _is_openapi_document(data: dict[str, Any]) -> bool:
    return isinstance(data.get("openapi"), str) or isinstance(data.get("swagger"), str)


def _looks_like_json_schema(data: dict[str, Any]) -> bool:
    return not _is_openapi_document(data) and bool(JSON_SCHEMA_KEYS & data.keys())


def _iter_schema_files(base_path: Path) -> Iterator[Path]:
    for path in sorted(base_path.rglob("*")):
        if path.suffix in SCHEMA_FILE_SUFFIXES:
            yield path


def _relative_case_path(path: Path) -> str:
    for base_name, base_path in (("jsonschema", JSON_SCHEMA_DATA_PATH), ("openapi", OPEN_API_DATA_PATH)):
        if path.is_relative_to(base_path):
            return f"{base_name}/{path.relative_to(base_path).as_posix()}"
    return path.as_posix()


def _iter_openapi_json_body_schemas(document: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    match document.get("paths"):
        case dict() as paths:
            for path_name, path_item in paths.items():
                if not isinstance(path_item, dict):
                    continue
                for method, operation in path_item.items():
                    if method.startswith("x-") or not isinstance(operation, dict):
                        continue
                    if isinstance(request_body := operation.get("requestBody"), dict):
                        yield from _iter_media_type_schemas(f"paths.{path_name}.{method}.requestBody", request_body)
                    if isinstance(responses := operation.get("responses"), dict):
                        for status_code, response in responses.items():
                            if isinstance(response, dict):
                                yield from _iter_media_type_schemas(
                                    f"paths.{path_name}.{method}.responses.{status_code}",
                                    response,
                                )


def _iter_media_type_schemas(prefix: str, container: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    match container.get("content"):
        case dict() as content:
            for media_type, media_type_object in content.items():
                if (
                    media_type == "application/json"
                    and isinstance(media_type_object, dict)
                    and isinstance(schema := media_type_object.get("schema"), dict)
                ):
                    yield f"{prefix}.content.application/json", schema


def _make_jsonschema_case(path: Path, schema: dict[str, Any]) -> SchemaCase:
    case_id = _relative_case_path(path)
    normalized_schema = _normalize_schema_dialect(schema)
    return SchemaCase(
        id=case_id,
        input_file_type="jsonschema",
        source_path=path,
        source_schema=deepcopy(normalized_schema),
        codegen_schema=deepcopy(normalized_schema),
        temp_input_suffix=path.suffix,
        backend_extra_args=PAYLOAD_BACKEND_EXTRA_ARGS_BY_CASE_ID.get(case_id, {}),
    )


def _make_openapi_case(path: Path, document: dict[str, Any], candidate_name: str, schema: dict[str, Any]) -> SchemaCase:
    components = _openapi_components(document)
    referenced_components = _referenced_openapi_components(schema, components)
    json_schema = {
        **_to_json_schema(schema),
        "components": {"schemas": _to_json_schema_map(referenced_components)},
    }
    _apply_every_discriminator_payload_constraints(json_schema)
    _apply_component_discriminator_payload_constraints(json_schema)
    codegen_schema = {
        "openapi": document.get("openapi", "3.0.0"),
        "info": (
            document.get("info") if isinstance(document.get("info"), dict) else {"title": "Payload", "version": "1"}
        ),
        "paths": {},
        "components": {
            "schemas": {
                PAYLOAD_CLASS_NAME: schema,
                **referenced_components,
            }
        },
    }
    case_id = f"{_relative_case_path(path)}::{candidate_name}"
    return SchemaCase(
        id=case_id,
        input_file_type="openapi",
        source_path=path,
        source_schema=json_schema,
        codegen_schema=codegen_schema,
        temp_input_suffix=".yaml",
        backend_extra_args=PAYLOAD_BACKEND_EXTRA_ARGS_BY_CASE_ID.get(case_id, {}),
    )


SchemaObject: TypeAlias = dict[str, Any]
"""A schema read from a file."""


class Candidate(NamedTuple):
    """What a schema file offers the suite: the schema the skip decision judges, and how to make its case."""

    id: str
    is_openapi: bool
    schema: SchemaObject
    make: Callable[[], SchemaCase]


_SCHEMA_REASONS: dict[tuple[bytes, bool], str | None] = {}
"""Why each schema met in this process is excluded, by its pickled form: equal schemas, one verdict."""


def _schema_skip_reason(schema: SchemaObject, *, is_openapi: bool) -> str | None:
    """Return the ``_schema_exclusion_reason`` of a schema, once per distinct schema of the process.

    The checks that only read the schema run first: a schema one of them excludes has some reason in any order, so
    it skips the metaschema validation. A check that fails on a schema leaves the verdict to the full order.
    """
    if (key := (pickle.dumps(schema), is_openapi)) not in _SCHEMA_REASONS:
        reason = None
        with suppress(Exception):
            reason = _schema_exclusion_reason(schema, is_openapi=is_openapi, cheap_only=True)
        _SCHEMA_REASONS[key] = reason or _schema_exclusion_reason(schema, is_openapi=is_openapi)
    return _SCHEMA_REASONS[key]


def _skip_reason(candidate: Candidate) -> str | None:
    """Return why the suite runs no payload test for a candidate, or None when it runs them.

    This is the one decision of which candidates become cases: the readers keep the cases of the candidates it finds
    no reason for, and the listing of the skips stores the reasons it gives. A candidate that references a component
    named like the payload class is left out: its case could not hold both under that name.
    """
    if candidate.is_openapi and PAYLOAD_CLASS_NAME in candidate.schema["components"]["schemas"]:
        return "a component is named like the payload class"
    if reason := _schema_skip_reason(candidate.schema, is_openapi=candidate.is_openapi):
        return reason
    return "the case is in EXCLUDED_CASES" if candidate.id in EXCLUDED_CASES else None


def _iter_openapi_schema_candidates(document: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    for name, schema in _openapi_components(document).items():
        if isinstance(schema, dict):
            yield f"components.schemas.{name}", schema
    yield from _iter_openapi_json_body_schemas(document)


def _jsonschema_file_candidates(path: Path) -> Iterator[Candidate]:
    """Yield the candidate of a JSON Schema file, whether the suite runs it or not."""
    if _looks_like_json_schema(schema := _load_mapping(path)):
        yield Candidate(
            _relative_case_path(path), is_openapi=False, schema=schema, make=lambda: _make_jsonschema_case(path, schema)
        )


def _openapi_file_candidates(path: Path) -> Iterator[Candidate]:
    """Yield the candidate of each component and JSON body of an OpenAPI document, whether the suite runs it or not.

    Each candidate is judged with the components it references, as its case holds them: alone, a reference to another
    component of the document would be unresolved. A case that holds a dotted component name generates a package
    (``SchemaCase.modular``).
    """
    document = _load_mapping(path)
    if not _is_openapi_document(document):
        return
    for name, schema in _iter_openapi_schema_candidates(document):
        case = _make_openapi_case(path, document, name, schema)
        yield Candidate(case.id, is_openapi=True, schema=case.source_schema, make=lambda case=case: case)


def _judged_candidates(
    path: Path, read: Callable[[Path], Iterator[Candidate]]
) -> Iterator[tuple[Candidate, str | None]]:
    """Yield each candidate of a file with the reason it is skipped, None for the cases of the suite."""
    for candidate in read(path):
        yield candidate, _skip_reason(candidate)


def _file_cases(path: Path, read: Callable[[Path], Iterator[Candidate]]) -> list[SchemaCase]:
    """Return the cases of a file: the candidates the decision finds no reason to skip."""
    return [candidate.make() for candidate, reason in _judged_candidates(path, read) if reason is None]


def _candidate_files() -> list[CandidateFile]:
    """Return each schema fixture file that may hold cases, in discovery order, with the reader of its candidates."""
    return [
        (path, read)
        for base_path, read in (
            (JSON_SCHEMA_DATA_PATH, _jsonschema_file_candidates),
            (OPEN_API_DATA_PATH, _openapi_file_candidates),
        )
        for path in _iter_schema_files(base_path)
        if _relative_case_path(path) not in EXCLUDED_FILES
    ]


def _iter_case_candidates() -> Iterator[SchemaCase]:
    for path, read in _candidate_files():
        yield from _file_cases(path, read)


_CHUNKS_PER_WORKER = 4
_CHUNK_WAIT_SECONDS = 30.0
"""How long the workers wait for the chunks other workers claimed before reading the rest themselves.

A claim that outlives this has lost its reader (a killed worker leaves its claim behind); reading a chunk takes
seconds.
"""


def _read_chunk(files: list[CandidateFile]) -> list[list[SchemaCase]]:
    return list(starmap(_file_cases, files))


def _claim(path: Path) -> bool:
    """Create ``path`` unless it exists; a missing directory or any other failure claims nothing either."""
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except OSError:
        return False
    return True


def _produce_chunk(result: Path, claim: Path, files: list[CandidateFile]) -> None:
    """Write the cases of a chunk's files to ``result`` unless another process has claimed the chunk.

    A claim stays once the cases are written; reading that fails releases it, so that a waiting process reads the
    chunk itself and fails alike instead of waiting. The directory is made again when a worker that exited removed
    it, for a worker that pytest-xdist starts in place of a crashed one; a failure of the shared files leaves the chunk
    to be read where it is needed.
    """
    with suppress(OSError):
        result.parent.mkdir(exist_ok=True)
    if _claim(claim):
        with ExitStack() as release:
            release.callback(claim.unlink, missing_ok=True)
            cases = pickle.dumps(_read_chunk(files), pickle.HIGHEST_PROTOCOL)
            with suppress(OSError):
                partial = result.with_suffix(f".{os.getpid()}.partial")
                partial.write_bytes(cases)
                partial.replace(result)
                release.pop_all()


def _chunk_cases(result: Path, claim: Path, files: list[CandidateFile], deadline: float) -> list[list[SchemaCase]]:
    """Return the cases another process wrote for the chunk, else read it here once ``deadline`` has passed."""
    while True:
        with suppress(OSError):
            return pickle.loads(result.read_bytes())
        if time.monotonic() >= deadline:
            return _read_chunk(files)
        _produce_chunk(result, claim, files)
        time.sleep(0.005)


def _discover_cases() -> list[SchemaCase]:
    """Return the cases of every candidate file, reading each chunk of the files once among the workers of a run.

    The pytest-xdist workers of one run (one test run id, one parent process) read the chunks no worker has claimed,
    their own first, and take the cases of the other chunks from the files their readers wrote; a chunk whose claim
    still has no cases after ``_CHUNK_WAIT_SECONDS``, or whose shared files are gone, is read where it is needed. A
    process outside such a run, or started by a test, reads every chunk itself. Either way each file's cases come
    from the same readers, in the order of the files.
    """
    worker = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
    chunks = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1")) * _CHUNKS_PER_WORKER
    run = os.environ.get("PYTEST_XDIST_TESTRUNUID") or uuid.uuid4().hex
    directory = Path(tempfile.gettempdir()) / f"dcg-payload-cases-{run}-{os.getppid()}"
    atexit.register(shutil.rmtree, directory, ignore_errors=True)
    files = _candidate_files()
    first = worker * _CHUNKS_PER_WORKER
    for chunk in (*range(first, chunks), *range(first)):
        _produce_chunk(directory / f"{chunk}.pickle", directory / f"{chunk}.claim", files[chunk::chunks])
    by_file: list[list[SchemaCase]] = [[] for _ in files]
    deadline = time.monotonic() + _CHUNK_WAIT_SECONDS
    for chunk in range(chunks):
        by_file[chunk::chunks] = _chunk_cases(
            directory / f"{chunk}.pickle", directory / f"{chunk}.claim", files[chunk::chunks], deadline
        )
    return [case for cases in by_file for case in cases]


def discover_skips(cases: list[SchemaCase]) -> tuple[list[str], dict[str, list[str]]]:
    """Return what the skipped candidates show, from one walk over every candidate with the reason it is skipped.

    The listing holds what only changes when a case is skipped or stops being held, never a total that grows with
    every schema file: the OpenAPI candidates whose case still holds a reference it cannot resolve (the case holds
    the components it references; a reference to another part of the document or to nothing stays unresolved), and
    the distinct reasons that skip a candidate, per kind of case. A case-specific reason of ``EXCLUDED_CASES``
    counts as one reason. A reason that starts to skip a kind of case, or stops, shows; an existing reason that
    skips more cases does not.

    Also returns the candidates the decision does not skip but ``cases`` lacks, whichever reader dropped them.
    """
    unresolved: list[str] = []
    reasons: dict[str, set[str]] = {"jsonschema": set(), "openapi": set(), "openapi generated as a package": set()}
    unselected: list[str] = []
    selected = {case.id for case in cases}
    for path, read in _candidate_files():
        for candidate, reason in _judged_candidates(path, read):
            kind = "openapi" if candidate.is_openapi else "jsonschema"
            if candidate.is_openapi and _has_unresolved_internal_ref(candidate.schema):
                unresolved.append(candidate.id)
            if reason is None:
                if candidate.id not in selected:
                    unselected.append(candidate.id)
                continue
            reasons[kind].add(reason)
            if candidate.is_openapi and candidate.make().modular:
                reasons["openapi generated as a package"].add(reason)
    return unselected, {
        "openapi skipped for an unresolved internal $ref": unresolved,
        **{f"{kind}: reasons that skip a case": sorted(found) for kind, found in reasons.items()},
    }


def discover_unaccounted_files(cases: list[SchemaCase]) -> list[str]:
    """Return schema fixture files that are runnable but neither tested nor excluded."""
    accounted = {_relative_case_path(case.source_path) for case in cases} | set(EXCLUDED_FILES)
    excluded_case_files = {case_id.split("::", 1)[0] for case_id in EXCLUDED_CASES}
    accounted.update(excluded_case_files)
    return sorted({
        case_path
        for case in _iter_case_candidates()
        if (case_path := _relative_case_path(case.source_path)) not in accounted
    })


def __getattr__(name: str) -> list[SchemaCase]:
    if name != "SCHEMA_CASES":
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    cases = _discover_cases()
    globals()["SCHEMA_CASES"] = cases
    return cases
