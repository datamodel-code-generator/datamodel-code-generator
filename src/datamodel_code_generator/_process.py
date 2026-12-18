"""The one place that starts another program and returns what it printed (the code formatter and ``protoc``)."""

from __future__ import annotations

import sys
from functools import partial
from importlib import import_module
from typing import TYPE_CHECKING, Any

from datamodel_code_generator._lazy_exports import module_hooks as _module_hooks

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path
    from typing import TypeAlias

    ProcessResult: TypeAlias = subprocess.CompletedProcess[bytes]

__getattr__, __dir__ = _module_hooks(__name__, {"subprocess": partial(import_module, "subprocess")}, cache=True)


def run_captured(
    command: tuple[str, ...], *, cwd: Path | str | None = None, stdin: bytes | None = None
) -> ProcessResult:
    """Run `command` and return its exit code, standard output and standard error as bytes; never raise on a code."""
    kwargs: dict[str, Any] = {}
    if stdin is not None:
        kwargs["input"] = stdin
    return sys.modules[__name__].subprocess.run(
        command,
        capture_output=True,
        check=False,
        cwd=cwd,
        **kwargs,
    )
