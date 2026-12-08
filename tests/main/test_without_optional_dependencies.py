"""Generation on an install without the optional dependencies (black, isort, jinja2, genson, argcomplete).

These packages become optional extras (docs/dependency-migration.md). Each case runs in a fresh interpreter whose
``sys.modules`` holds ``None`` for them before the first ``datamodel_code_generator`` import, as on a Pyodide or
``pip install datamodel-code-generator`` install, so a module-level import of one of them anywhere on the built-in
formatter path fails here in every environment. (In the test session they are already imported, which hides it.)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH

ROOT = Path(__file__).parents[2]
SRC = ROOT / "src"
OPTIONAL_PACKAGES = ("black", "isort", "jinja2", "genson", "argcomplete")

PERSON = JSON_SCHEMA_DATA_PATH / "person.json"
OPENAPI_JSON = OPEN_API_DATA_PATH / "type_union_nullable.json"
SINGULARIZE = OPEN_API_DATA_PATH / "singularize_last_word_of_item_names.yaml"

_RUNNER = textwrap.dedent(
    """
    import contextlib
    import io
    import json
    import runpy
    import sys
    from pathlib import Path

    spec = json.loads(sys.argv[1])
    for name in spec["blocked"]:
        sys.modules[name] = None

    if spec["kind"] == "cli":
        sys.argv = ["datamodel-codegen", *spec["args"]]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.suppress(SystemExit):
            runpy.run_module("datamodel_code_generator.__main__", run_name="__main__", alter_sys=True)
        print(json.dumps(stdout.getvalue()))
    else:
        import datamodel_code_generator as dcg

        path = Path(spec["path"])
        if spec["kind"] == "dynamic":
            print(json.dumps(sorted(dcg.generate_dynamic_models(json.loads(path.read_text(encoding="utf-8"))))))
        else:
            text = path.read_text(encoding="utf-8")
            source = {"str": text, "dict": json.loads(text) if spec["source"] == "dict" else None, "path": path}
            formatters = [dcg.Formatter.BUILTIN] if spec["builtin"] else []
            print(json.dumps(dcg.generate(
                source[spec["source"]],
                input_file_type=dcg.InputFileType(spec["input_file_type"]),
                formatters=formatters,
                disable_timestamp=True,
                **spec["options"],
            )))
    """
)


def _run_without_optional_packages(spec: dict[str, object], *, blocked: tuple[str, ...] = OPTIONAL_PACKAGES) -> str:
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{SRC}{os.pathsep}{env.get('PYTHONPATH', '')}"
    result = subprocess.run(
        [sys.executable, "-c", _RUNNER, json.dumps({**spec, "blocked": blocked})],
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=60,
    )
    return json.loads(result.stdout)


def _generate(
    path: Path, source: str, input_file_type: str, *, builtin: bool = True, **options: object
) -> dict[str, object]:
    return {
        "kind": "generate",
        "path": str(path),
        "source": source,
        "input_file_type": input_file_type,
        "builtin": builtin,
        "options": options,
    }


@pytest.mark.parametrize("source", ["str", "dict", "path"])
@pytest.mark.parametrize(
    ("input_file_type", "input_path"),
    [pytest.param("jsonschema", PERSON, id="jsonschema"), pytest.param("openapi", OPENAPI_JSON, id="openapi")],
)
def test_generate_json_input_with_builtin_formatter(source: str, input_file_type: str, input_path: Path) -> None:
    """Test generate() of JSON Schema and OpenAPI JSON as str, dict and Path, with yaml missing as well."""
    output = _run_without_optional_packages(
        _generate(input_path, source, input_file_type), blocked=(*OPTIONAL_PACKAGES, "yaml")
    )
    assert_output(output, suffix=".py")


def test_generate_without_formatters() -> None:
    """Test generate() with no formatter at all."""
    assert_output(_run_without_optional_packages(_generate(PERSON, "path", "jsonschema", builtin=False)), suffix=".py")


def test_generate_singularize_last_word_with_builtin_formatter() -> None:
    """Test generate() with the inflect-based item naming and the built-in formatter."""
    spec = _generate(SINGULARIZE, "path", "openapi", singularize_last_word_of_item_names=True)
    assert_output(_run_without_optional_packages(spec), suffix=".py")


def test_generate_dynamic_models() -> None:
    """Test generate_dynamic_models() builds its models."""
    output = _run_without_optional_packages({"kind": "dynamic", "path": str(PERSON)})
    assert_output(json.dumps(output), suffix=".json")


@pytest.mark.parametrize(
    ("input_path", "input_file_type"),
    [
        pytest.param(PERSON, "jsonschema", id="explicit-jsonschema"),
        pytest.param(OPENAPI_JSON, "openapi", id="explicit-openapi"),
        pytest.param(PERSON, None, id="auto-detect-jsonschema"),
        pytest.param(OPENAPI_JSON, None, id="auto-detect-openapi"),
    ],
)
def test_cli_builtin_formatter(input_path: Path, input_file_type: str | None) -> None:
    """Test the CLI with --formatters builtin, with an explicit input file type and with auto-detection."""
    args = ["--input", str(input_path), "--formatters", "builtin", "--disable-timestamp"]
    if input_file_type:
        args += ["--input-file-type", input_file_type]
    output = _run_without_optional_packages({"kind": "cli", "args": args}, blocked=(*OPTIONAL_PACKAGES, "yaml"))
    assert_output(output, suffix=".py")
