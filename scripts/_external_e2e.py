"""Helpers the external-corpus runners (``scripts/run_*_e2e.py``) share to import generated models."""

from __future__ import annotations

import argparse
import ast
import importlib
import sys
import tempfile
import time
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType


def iter_generated_modules(generated: object) -> Iterable[tuple[tuple[str, ...] | None, str]]:
    """Normalize datamodel-code-generator single and multi-module outputs."""
    if isinstance(generated, str):
        yield None, generated
    elif isinstance(generated, Mapping):
        for raw_module_path, module_code in generated.items():
            module_path = raw_module_path if isinstance(raw_module_path, tuple) else (str(raw_module_path),)
            yield module_path, module_code


@contextmanager
def sys_path_entry(path: str) -> Generator[None]:
    """Temporarily prepend an import path."""
    sys.path.insert(0, path)
    try:
        yield
    finally:
        sys.path.remove(path)


def remove_imported_modules(module_prefix: str) -> None:
    """Remove generated modules from sys.modules after import validation."""
    for name in list(sys.modules):
        if name == module_prefix or name.startswith(f"{module_prefix}."):
            del sys.modules[name]


def import_module_from_path(module_name: str, module_path: Path) -> ModuleType:
    """Import a generated single-file module from a concrete path."""
    spec = spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        msg = f"Could not create import spec for {module_path}"
        raise ImportError(msg)
    module = module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def import_module_from_code(module_name: str, module_code: str, temp_prefix: str) -> ModuleType:
    """Import generated single-file code as a temporary Python module."""
    with tempfile.TemporaryDirectory(prefix=temp_prefix) as temporary_directory:
        module_path = Path(temporary_directory) / f"{module_name}.py"
        module_path.write_text(module_code, encoding="utf-8")
        return import_module_from_path(module_name, module_path)


def write_generated_module(path: Path, module_code: str) -> None:
    """Write a generated module, creating parent packages as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(module_code, encoding="utf-8")


def import_generated_modules(
    module_prefix: str,
    generated_modules: list[tuple[tuple[str, ...] | None, str]],
    temp_prefix: str,
) -> None:
    """Import generated single and multi-module output as executable Python models."""
    with tempfile.TemporaryDirectory(prefix=temp_prefix) as temporary_directory:
        temp_path = Path(temporary_directory)
        if len(generated_modules) == 1 and generated_modules[0][0] is None:
            module_path = temp_path / f"{module_prefix}.py"
            write_generated_module(module_path, generated_modules[0][1])
            import_module_from_path(module_prefix, module_path)
            return

        package_path = temp_path / module_prefix
        for module_path, module_code in generated_modules:
            if module_path is None:
                write_generated_module(package_path / "__init__.py", module_code)
                continue
            write_generated_module(package_path.joinpath(*module_path), module_code)

        with sys_path_entry(temporary_directory):
            importlib.import_module(module_prefix)
            for module_path, _module_code in generated_modules:
                if module_path is None:
                    continue
                module_parts = list(module_path)
                if module_parts[-1] == "__init__.py":
                    import_name = ".".join([module_prefix, *module_parts[:-1]])
                else:
                    import_name = ".".join([module_prefix, *module_parts[:-1], module_parts[-1].removesuffix(".py")])
                importlib.import_module(import_name)


def build_parser(
    description: str | None,
    root: str,
    root_help: str,
    expected: Mapping[str, str],
    progress: tuple[int, str] | None = None,
) -> argparse.ArgumentParser:
    """Build the command line the external-corpus runners share."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(root, type=Path, help=root_help)
    for flag, help_text in expected.items():
        parser.add_argument(flag, type=int, help=help_text)
    if progress is not None:
        default, unit = progress
        parser.add_argument(
            "--progress-interval",
            type=int,
            default=default,
            help=f"Print progress after this many {unit}. Use 0 to disable.",
        )
    parser.add_argument(
        "--max-failures",
        type=int,
        default=20,
        help="Maximum failures to print before returning a non-zero exit status.",
    )
    return parser


def resolve_root(path: Path, label: str) -> Path | None:
    """Resolve a corpus directory, or print why it is missing."""
    root = path.resolve()
    if root.is_dir():
        return root
    print(f"{label} directory does not exist: {root}", file=sys.stderr)
    return None


def count_mismatch(expected: int | None, found: int, noun: str) -> bool:
    """Print and return True when a pinned corpus count differs from what was found."""
    if expected is None or expected == found:
        return False
    print(f"Expected {expected} {noun}, found {found}.", file=sys.stderr)
    return True


def syntax_failure(code: str, label: str) -> str | None:
    """Return a failure line when code is not valid Python."""
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return f"{label}: invalid Python syntax at {exc.lineno}:{exc.offset}: {exc.msg}"
    return None


def module_failures(label: str, generated_modules: list[tuple[tuple[str, ...] | None, str]]) -> list[str]:
    """Return the failure lines for empty or invalid generated modules."""
    failures: list[str] = []
    for module_path, module_code in generated_modules:
        module_label = f"{label} {'/'.join(module_path) if module_path else '<single module>'}"
        if not isinstance(module_code, str) or not module_code.strip():
            failures.append(f"{module_label}: generated module is empty")
        elif failure := syntax_failure(module_code, module_label):
            failures.append(failure)
    return failures


def report_progress(interval: int, index: int, of: str, failures: list[str], started_at: float) -> None:
    """Print a progress line every interval checked items; ``of`` reads like "12 schemas"."""
    if interval and index % interval == 0:
        print(f"checked {index}/{of} ({len(failures)} failures, {time.monotonic() - started_at:.1f}s)")


def finish(checked: str, started_at: float, failures: list[str], label: str, max_failures: int) -> int:
    """Print the summary and the failures; return the runner's exit status."""
    print(f"{checked} in {time.monotonic() - started_at:.1f}s")
    if not failures:
        return 0
    print(f"{len(failures)} {label} e2e failures:", file=sys.stderr)
    for failure in failures[:max_failures]:
        print(f"  {failure}", file=sys.stderr)
    return 1
