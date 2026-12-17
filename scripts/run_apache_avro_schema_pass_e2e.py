"""Run Avro generation against the Apache Avro C schema pass corpus."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from datamodel_code_generator import InputFileType, generate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._external_e2e import (
    build_parser,
    count_mismatch,
    finish,
    import_module_from_code,
    remove_imported_modules,
    report_progress,
    resolve_root,
    syntax_failure,
)


def iter_schema_paths(schema_pass_root: Path) -> list[Path]:
    """Return Apache Avro C schema pass files in deterministic order."""
    return sorted(path for path in schema_pass_root.iterdir() if path.is_file())


def main() -> int:
    """Run the Apache Avro schema pass e2e check."""
    args = build_parser(
        __doc__,
        "schema_pass_root",
        "Path to apache/avro lang/c/tests/schema_tests/pass",
        {"--expected-schemas": "Expected number of schema pass files in the pinned Apache Avro corpus."},
        progress=(10, "schemas"),
    ).parse_args()
    if (schema_pass_root := resolve_root(args.schema_pass_root, "Apache Avro schema pass")) is None:
        return 2

    schema_paths = iter_schema_paths(schema_pass_root)
    if count_mismatch(args.expected_schemas, len(schema_paths), "Apache Avro schema pass files"):
        return 1

    failures: list[str] = []
    started_at = time.monotonic()
    for index, schema_path in enumerate(schema_paths, start=1):
        relative_schema_path = schema_path.relative_to(schema_pass_root)
        try:
            generated = generate(
                schema_path,
                input_file_type=InputFileType.Avro,
                disable_timestamp=True,
                formatters=[],
            )
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_schema_path}: generate failed with {type(exc).__name__}: {exc}")
            continue

        if not isinstance(generated, str) or not generated.strip():
            failures.append(f"{relative_schema_path}: generate returned no module code")
            continue

        if failure := syntax_failure(generated, str(relative_schema_path)):
            failures.append(failure)
            continue

        module_name = f"generated_avro_schema_{index}"
        try:
            import_module_from_code(module_name, generated, "dcg-apache-avro-")
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_schema_path}: generated module failed to import: {type(exc).__name__}: {exc}")
        finally:
            remove_imported_modules(module_name)

        report_progress(
            args.progress_interval, index, f"{len(schema_paths)} Apache Avro schema pass files", failures, started_at
        )

    return finish(
        f"checked {len(schema_paths)} Apache Avro schema pass files",
        started_at,
        failures,
        "Apache Avro schema pass",
        args.max_failures,
    )


if __name__ == "__main__":
    raise SystemExit(main())
