"""Helpers the external-corpus runners (``scripts/run_*_e2e.py``) share to import generated models."""

from __future__ import annotations

import importlib
import sys
import tempfile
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
