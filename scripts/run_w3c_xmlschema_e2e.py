"""Run XML Schema generation against the W3C XML Schema Test Suite."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from datamodel_code_generator import InputFileType, generate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._external_e2e import (
    build_parser,
    count_mismatch,
    finish,
    import_generated_modules,
    iter_generated_modules,
    module_failures,
    remove_imported_modules,
    report_progress,
    resolve_root,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

TEST_SUITE_NAMESPACE = "http://www.w3.org/XML/2004/xml-schema-test-suite/"
XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"


@dataclass(frozen=True)
class SchemaDocument:
    """A valid schemaDocument entry from a W3C testSet file."""

    test_set: Path
    schema_path: Path


def iter_valid_schema_documents(suite_root: Path) -> Iterable[SchemaDocument]:
    """Yield schemaDocument entries whose schemaTest expects a valid schema."""
    namespace = {"ts": TEST_SUITE_NAMESPACE}
    href_key = f"{{{XLINK_NAMESPACE}}}href"
    for test_set in sorted(suite_root.rglob("*.testSet")):
        tree = ET.parse(test_set)
        for schema_test in tree.findall(".//ts:schemaTest", namespace):
            expected = schema_test.find("ts:expected", namespace)
            if expected is None or expected.get("validity") != "valid":
                continue
            for schema_document in schema_test.findall("ts:schemaDocument", namespace):
                href = schema_document.get(href_key)
                if href:
                    yield SchemaDocument(
                        test_set=test_set,
                        schema_path=(test_set.parent / href).resolve(),
                    )


def main() -> int:
    """Run the W3C XML Schema generation e2e check."""
    args = build_parser(
        __doc__,
        "suite_root",
        "Path to a checkout of https://github.com/w3c/xsdtests",
        {
            "--expected-documents": "Expected number of valid schemaDocument entries in the pinned W3C suite.",
            "--expected-unique-documents": (
                "Expected number of unique valid schemaDocument paths in the pinned W3C suite."
            ),
        },
        progress=(500, "unique schemas"),
    ).parse_args()
    if (suite_root := resolve_root(args.suite_root, "W3C XML Schema Test Suite")) is None:
        return 2

    documents = list(iter_valid_schema_documents(suite_root))
    unique_paths = sorted({document.schema_path for document in documents})
    missing_paths = [path for path in unique_paths if not path.is_file()]
    if missing_paths:
        print("W3C XML Schema Test Suite has missing schemaDocument files:", file=sys.stderr)
        for path in missing_paths[: args.max_failures]:
            print(f"  {path}", file=sys.stderr)
        return 1

    if count_mismatch(args.expected_documents, len(documents), "valid schemaDocument entries"):
        return 1
    if count_mismatch(args.expected_unique_documents, len(unique_paths), "unique valid schemaDocument paths"):
        return 1

    failures: list[str] = []
    started_at = time.monotonic()
    for index, schema_path in enumerate(unique_paths, start=1):
        relative_schema_path = schema_path.relative_to(suite_root).as_posix()
        try:
            generated = generate(
                schema_path,
                input_file_type=InputFileType.XMLSchema,
                disable_timestamp=True,
                formatters=[],
            )
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_schema_path}: generate failed with {type(exc).__name__}: {exc}")
            continue

        generated_modules = list(iter_generated_modules(generated))
        if not generated_modules:
            failures.append(f"{relative_schema_path}: generate returned no modules")
            continue

        failures.extend(module_failures(relative_schema_path, generated_modules))

        module_prefix = f"generated_schema_{index}"
        try:
            import_generated_modules(module_prefix, generated_modules, "dcg-w3c-xmlschema-")
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_schema_path}: generated modules failed to import: {type(exc).__name__}: {exc}")
        finally:
            remove_imported_modules(module_prefix)

        report_progress(
            args.progress_interval, index, f"{len(unique_paths)} unique valid schemaDocuments", failures, started_at
        )

    return finish(
        f"checked {len(documents)} valid schemaDocument entries ({len(unique_paths)} unique paths)",
        started_at,
        failures,
        "W3C XML Schema",
        args.max_failures,
    )


if __name__ == "__main__":
    raise SystemExit(main())
