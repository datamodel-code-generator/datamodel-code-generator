"""Command line shared by the registry documentation builders (deprecations and experimental features)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

ROOT = Path(__file__).resolve().parents[1]
SRC_PATH = ROOT / "src"

if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

from datamodel_code_generator.deprecations import (  # noqa: E402
    render_deprecations_markdown,
    render_release_note_deprecations,
)
from datamodel_code_generator.experimental import (  # noqa: E402
    render_experimental_features_markdown,
    render_release_note_experimental_features,
)

if TYPE_CHECKING:
    from collections.abc import Callable


def _run(
    *,
    script: str,
    kind: str,
    docs_name: str,
    render_page: Callable[[], str],
    render_notes: Callable[[str], str],
) -> int:
    """Generate or check docs/<docs_name>.md, or print the release-note sections of a version."""
    docs_path = ROOT / "docs" / f"{docs_name}.md"
    parser = argparse.ArgumentParser(description=f"Build {kind} documentation")
    parser.add_argument("--check", action="store_true", help=f"Check whether docs/{docs_name}.md is up to date")
    parser.add_argument(
        "--release-notes",
        metavar="VERSION",
        help=f"Print release-note {kind} sections for a version instead of writing docs",
    )
    args = parser.parse_args()
    if args.release_notes:
        print(render_notes(args.release_notes), end="")
        return 0

    content = render_page().rstrip() + "\n"
    if not args.check:
        docs_path.write_text(content, encoding="utf-8")
        return 0
    if not docs_path.exists() or docs_path.read_text(encoding="utf-8").rstrip() + "\n" != content:
        print(f"{kind.capitalize()} docs are out of date.", file=sys.stderr)
        print(f"Run 'python scripts/{script}' to update.", file=sys.stderr)
        return 1
    return 0


def build_deprecation_docs() -> int:
    """Run scripts/build_deprecation_docs.py."""
    return _run(
        script="build_deprecation_docs.py",
        kind="deprecation",
        docs_name="deprecations",
        render_page=render_deprecations_markdown,
        render_notes=render_release_note_deprecations,
    )


def build_experimental_docs() -> int:
    """Run scripts/build_experimental_docs.py."""
    return _run(
        script="build_experimental_docs.py",
        kind="experimental feature",
        docs_name="experimental",
        render_page=render_experimental_features_markdown,
        render_notes=render_release_note_experimental_features,
    )
