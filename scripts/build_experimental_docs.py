"""Generate experimental feature documentation and release-note snippets.

Usage:
    python scripts/build_experimental_docs.py
    python scripts/build_experimental_docs.py --check
    python scripts/build_experimental_docs.py --release-notes 0.59.0
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._registry_docs import build_experimental_docs

if __name__ == "__main__":
    raise SystemExit(build_experimental_docs())
