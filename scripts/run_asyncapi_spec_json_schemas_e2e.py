"""Run generation against the AsyncAPI spec JSON Schemas."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from datamodel_code_generator import InputFileType, generate, load_data

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._external_e2e import (
    build_parser,
    count_mismatch,
    finish,
    import_generated_modules,
    iter_generated_modules,
    module_failures,
    remove_imported_modules,
    resolve_root,
    write_generated_module,
)

if TYPE_CHECKING:
    from collections.abc import Iterable


STABLE_SCHEMA_NAME_PATTERN = re.compile(r"^\d+\.\d+\.\d+\.json$")


def iter_stable_schema_paths(schemas_root: Path) -> Iterable[Path]:
    """Yield stable AsyncAPI schema version files."""
    yield from sorted(
        (path for path in schemas_root.iterdir() if STABLE_SCHEMA_NAME_PATTERN.fullmatch(path.name)),
        key=lambda path: tuple(int(part) for part in path.stem.split(".")),
    )


def write_local_http_refs(schema_path: Path, local_ref_root: Path) -> None:
    """Mirror URL-keyed definitions for --http-local-ref-path resolution."""
    raw = load_data(schema_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return
    definitions = raw.get("definitions")
    if not isinstance(definitions, dict):
        return
    for key, value in definitions.items():
        if not isinstance(key, str) or not key.startswith(("http://", "https://")):
            continue
        parsed = urlparse(key)
        if not parsed.netloc:
            continue
        local_path = local_ref_root.joinpath(parsed.netloc, *[part for part in parsed.path.split("/") if part])
        write_generated_module(local_path, json_dumps(value))
        if not local_path.suffix:
            write_generated_module(local_path.with_name(f"{local_path.name}.json"), json_dumps(value))


def json_dumps(value: object) -> str:
    """Dump JSON with deterministic formatting."""
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def main() -> int:
    """Run the AsyncAPI spec JSON Schemas e2e check."""
    args = build_parser(
        __doc__,
        "schemas_root",
        "Path to asyncapi/spec-json-schemas/schemas",
        {"--expected-schemas": "Expected number of stable schema files in the pinned AsyncAPI schema suite."},
    ).parse_args()
    if (schemas_root := resolve_root(args.schemas_root, "AsyncAPI spec JSON Schemas")) is None:
        return 2

    schema_paths = list(iter_stable_schema_paths(schemas_root))
    if count_mismatch(args.expected_schemas, len(schema_paths), "stable schemas"):
        return 1

    failures: list[str] = []
    started_at = time.monotonic()
    for index, schema_path in enumerate(schema_paths, start=1):
        with tempfile.TemporaryDirectory(prefix=f"dcg-asyncapi-http-refs-{index}-") as local_ref_dir:
            local_ref_root = Path(local_ref_dir)
            write_local_http_refs(schema_path, local_ref_root)
            try:
                generated = generate(
                    schema_path,
                    input_file_type=InputFileType.JsonSchema,
                    disable_timestamp=True,
                    formatters=[],
                    http_local_ref_path=local_ref_root,
                )
            except Exception as exc:  # noqa: BLE001
                failures.append(f"{schema_path.name}: generate failed with {type(exc).__name__}: {exc}")
                continue

        generated_modules = list(iter_generated_modules(generated))
        if not generated_modules:
            failures.append(f"{schema_path.name}: generate returned no modules")
            continue

        failures.extend(module_failures(schema_path.name, generated_modules))

        module_prefix = f"generated_asyncapi_schema_{index}"
        try:
            import_generated_modules(module_prefix, generated_modules, "dcg-asyncapi-schemas-")
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{schema_path.name}: generated modules failed to import: {type(exc).__name__}: {exc}")
        finally:
            remove_imported_modules(module_prefix)

    return finish(
        f"checked {len(schema_paths)} stable AsyncAPI spec JSON Schemas",
        started_at,
        failures,
        "AsyncAPI spec JSON Schemas",
        args.max_failures,
    )


if __name__ == "__main__":
    raise SystemExit(main())
