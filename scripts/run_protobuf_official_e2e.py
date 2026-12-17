"""Run Protocol Buffers generation against the official protobuf .proto corpus."""

from __future__ import annotations

import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from datamodel_code_generator import InputFileType, generate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._external_e2e import (
    build_parser,
    count_mismatch,
    finish,
    import_module_from_code,
    report_progress,
    resolve_root,
    syntax_failure,
)

if TYPE_CHECKING:
    from collections.abc import Generator


SKIP_NAME_PARTS = ("bad_identifiers", "invalid", "unstable")
SKIP_FILE_NAMES = {"unittest_empty.proto"}
SKIP_TEXT_MARKERS = (
    'edition = "UNSTABLE"',
    'edition = "2024"',
    'edition = "999',
)


def iter_proto_paths(corpus_root: Path) -> list[Path]:
    """Return official protobuf corpus files that should compile with bundled protoc."""
    roots = [corpus_root / "src", corpus_root / "conformance", corpus_root / "benchmarks"]
    paths: list[Path] = []
    for root in roots:
        if root.is_dir():
            paths.extend(path for path in root.rglob("*.proto") if path.is_file())
    return [path for path in sorted(paths) if not should_skip(path)]


def should_skip(path: Path) -> bool:
    """Skip upstream parser-negative fixtures and schemas unsupported by bundled protoc."""
    if path.name in SKIP_FILE_NAMES or any(part in path.name for part in SKIP_NAME_PARTS):
        return True
    text = path.read_text(encoding="utf-8", errors="ignore")
    return any(marker in text for marker in SKIP_TEXT_MARKERS)


def corpus_working_directory(corpus_root: Path, proto_path: Path) -> Path:
    """Choose an include-root cwd that matches how the upstream proto imports are written."""
    src_root = corpus_root / "src"
    conformance_root = corpus_root / "conformance"
    if src_root in proto_path.parents:
        return src_root
    if conformance_root in proto_path.parents:
        return corpus_root
    return proto_path.parent


@contextmanager
def working_directory(path: Path) -> Generator[None, None, None]:
    """Temporarily change cwd so list[Path] generation preserves corpus-relative imports."""
    old_cwd = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old_cwd)


def main() -> int:
    """Run the official protobuf corpus e2e check."""
    args = build_parser(
        __doc__,
        "corpus_root",
        "Path to a checkout of https://github.com/protocolbuffers/protobuf",
        {"--expected-schemas": "Expected number of official protobuf .proto files in the pinned corpus subset."},
        progress=(10, "schemas"),
    ).parse_args()
    if (corpus_root := resolve_root(args.corpus_root, "Protocol Buffers corpus")) is None:
        return 2

    proto_paths = iter_proto_paths(corpus_root)
    if count_mismatch(args.expected_schemas, len(proto_paths), "official protobuf schemas"):
        return 1

    failures: list[str] = []
    started_at = time.monotonic()
    for index, proto_path in enumerate(proto_paths, start=1):
        relative_proto_path = proto_path.relative_to(corpus_root)
        try:
            with working_directory(corpus_working_directory(corpus_root, proto_path)):
                generated = generate(
                    cast(Any, [proto_path]),  # noqa: TC006 - keep Any visible to CodeQL and ty.
                    input_file_type=InputFileType.Protobuf,
                    disable_timestamp=True,
                    formatters=[],
                )
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_proto_path}: generate failed with {type(exc).__name__}: {exc}")
            continue

        if not isinstance(generated, str) or not generated.strip():
            failures.append(f"{relative_proto_path}: generate returned no module code")
            continue

        if failure := syntax_failure(generated, str(relative_proto_path)):
            failures.append(failure)
            continue

        module_name = f"generated_protobuf_schema_{index}"
        try:
            import_module_from_code(module_name, generated, "dcg-protobuf-official-")
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{relative_proto_path}: generated module failed to import: {type(exc).__name__}: {exc}")
        finally:
            sys.modules.pop(module_name, None)

        report_progress(
            args.progress_interval, index, f"{len(proto_paths)} official protobuf schemas", failures, started_at
        )

    return finish(
        f"checked {len(proto_paths)} official protobuf schemas",
        started_at,
        failures,
        "official protobuf",
        args.max_failures,
    )


if __name__ == "__main__":
    raise SystemExit(main())
