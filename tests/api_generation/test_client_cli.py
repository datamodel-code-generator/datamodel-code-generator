"""Generate the client target from the command line and pyproject.toml: settings, precedence, and refusals."""

from __future__ import annotations

import ast
import json
import shutil
import warnings
from pathlib import Path
from typing import Any

import pytest

from datamodel_code_generator import LeftoverFilesWarning, generate, load_pyproject_config
from datamodel_code_generator.__main__ import Exit
from tests.api_generation.support.client_generation import (
    client_cli_arguments,
    client_cli_modules,
    client_generate_options,
    prepare_client_case,
)
from tests.conftest import assert_generated_modules_output, assert_output
from tests.main.conftest import run_main_and_assert, run_main_with_args, run_main_with_system_exit

DATA = Path(__file__).parents[1] / "data"
SOURCE = DATA / "generation_platform" / "client"
CLI = SOURCE / "cli"
OPTIONS = [
    *("--target-python-version", "3.11", "--openapi-scopes", "schemas", "api"),
    *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
]
ASYNCAPI_OPTIONS = [
    *("--target-python-version", "3.11", "--output-model-type", "pydantic_v2.BaseModel"),
    *("--formatters", "builtin", "--disable-timestamp"),
]
PACKAGES = ["--client-package", "client", "--client-model-package", "models"]
CLIENT = ["--generate-client", "httpx2", "--client-output", "client", *PACKAGES]
MISSING = ["--use-missing-sentinel", "--target-pydantic-version", "2.14"]
SENTINEL_TARGET = (
    "Error: The client target needs --target-pydantic-version 2.14 for --use-missing-sentinel, so that the models "
    "import MISSING from pydantic\n"
)
DOC_OPTIONS = ["--input-file-type", "openapi", "--output", "models.py", *OPTIONS, *CLIENT]
DOC_INPUT = "generation_platform/client/cli/options.yaml"
SYNC = "client/resources/pets/_sync.py"


def _inputs(root: Path, *pyproject: str) -> list[tuple[Path, Path]]:
    return [
        (CLI / "options.yaml", root / "options.yaml"),
        (CLI / "protocols.json", root / "protocols.json"),
        *((CLI / name, root / "pyproject.toml") for name in pyproject),
    ]


def _copy(root: Path, *pyproject: str) -> None:
    for source, destination in _inputs(root, *pyproject):
        shutil.copy2(source, destination)


def _methods(module: Path, root: Path) -> str:
    """Name each method of the module's first resource class with its keyword and variadic keyword arguments."""
    resource = next(
        node
        for node in ast.parse(module.read_text(encoding="utf-8")).body
        if isinstance(node, ast.ClassDef) and node.name.endswith("Resource")
    )
    methods: dict[str, list[str]] = {}
    for node in resource.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith(("_", "with_")):
            continue
        methods[node.name] = [argument.arg for argument in node.args.kwonlyargs]
        if (variadic := node.args.kwarg) is not None:
            methods[node.name].append(f"**{variadic.arg}")
    return f"# {module.relative_to(root).as_posix()}\n" + "".join(
        f"{name}({', '.join(arguments)})\n" for name, arguments in methods.items()
    )


_NEW_LETTER_DOCUMENT = {
    "openapi": "3.1.0",
    "info": {"title": "Pets", "version": "1"},
    "servers": [{"url": "https://example.com"}],
    "paths": {
        "/pets": {
            "get": {
                "operationId": "listPets",
                "summary": "List \U0001e4d0 pets",
                "tags": ["pets"],
                "parameters": [{"name": "q\U0001e4d0", "in": "query", "schema": {"type": "string"}}],
                "responses": {
                    "200": {
                        "description": "ok \U0001e4d0",
                        "content": {"application/json": {"schema": {"type": "string"}}},
                    }
                },
            }
        }
    },
}
"""An operation whose summary, query parameter and response hold U+1E4D0, a letter Python 3.11 does not print."""


def test_client_cli_quotes_text_alike_whatever_python_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the names of an operation's parameters as the newest Python writes them, whatever Python generates them.

    ``repr()`` of Python 3.11 escapes U+1E4D0, which later Pythons print as itself.
    """
    monkeypatch.chdir(tmp_path)
    Path("api.json").write_text(json.dumps(_NEW_LETTER_DOCUMENT), encoding="utf-8")
    run_main_with_args([
        "--input",
        "api.json",
        "--input-file-type",
        "openapi",
        "--output",
        "models.py",
        *OPTIONS,
        *CLIENT,
    ])
    assert_output((tmp_path / "client" / "_operations.py").read_text(encoding="utf-8"), suffix=".py")


def test_client_cli_generate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the models and the client package, find nothing to change, then report an edited file as a difference."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT],
        copy_files=_inputs(tmp_path),
        name="model",
    )
    assert_output(capsys.readouterr().err, name="stderr")
    assert_output((tmp_path / SYNC).read_text(encoding="utf-8"), name="client", suffix=".py")
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--check"],
        capsys=capsys,
        assert_no_stderr=True,
        name="model",
    )
    (tmp_path / SYNC).write_text("# edited\n", encoding="utf-8")
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--check"],
        expected_exit=Exit.DIFF,
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize("job", [[], ["--job", "client"]], ids=["options", "job"])
def test_client_cli_nested_models(
    job: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the models inside the client package, from options or a job: one tree to write and to check."""
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, *(["pyproject-nested-jobs.toml"] if job else []))
    arguments = job or [
        *("--input", "options.yaml", "--input-file-type", "openapi", "--output", "client/models.py"),
        *OPTIONS,
        *CLIENT,
        *("--client-model-package", "client.models"),
    ]
    run_main_with_args(arguments)
    assert_output(capsys.readouterr().err, name="stderr")
    assert_output((tmp_path / "client" / "models.py").read_text(encoding="utf-8"), suffix=".py")
    run_main_with_args([*arguments, "--check"], capsys=capsys, assert_no_stderr=True)
    (tmp_path / "client" / "extensions.py").write_text("# User extension\n", encoding="utf-8")
    (tmp_path / "client" / "models.py").unlink()
    run_main_with_args(
        [*arguments, "--check"],
        expected_exit=Exit.DIFF,
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize("form", ["pyproject", "options", "python", "loaded"])
@pytest.mark.parametrize("case", ["pets-unpack", "retries", "compression", "auth", "media", "fields"])
def test_client_cli_equivalence(
    case: str, form: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the package the Python settings of a case render, from its pyproject.toml keys, options, or generate().

    Tables of pyproject.toml are inline JSON on the command line and mappings in generate(), which also loads the
    keys from another directory.
    """
    monkeypatch.chdir(tmp_path)
    prepare_client_case(case, tmp_path)
    pyproject = CLI / f"pyproject-{case}.toml"
    match form:
        case "pyproject":
            shutil.copy2(pyproject, tmp_path / "pyproject.toml")
            run_main_with_args([], capsys=capsys)
        case "options":
            run_main_with_args(client_cli_arguments(pyproject), capsys=capsys)
        case "python":
            source, options = client_generate_options(pyproject, tmp_path)
            generate(source, **options)
        case _:
            shutil.copy2(pyproject, tmp_path / "pyproject.toml")
            source, _ = client_generate_options(pyproject, tmp_path)
            (elsewhere := tmp_path / "elsewhere").mkdir()
            monkeypatch.chdir(elsewhere)
            generate(tmp_path / source, config=load_pyproject_config(tmp_path))
    _, modules = client_cli_modules(case, tmp_path)
    assert_generated_modules_output(modules)


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param([], id="base"),
        pytest.param(["--profile", "unpack"], id="profile"),
        pytest.param(["--profile", "unpack", "--client-signature-style", "explicit"], id="cli-over-profile"),
        pytest.param(["--client-body-arguments", "both"], id="operation-over-cli"),
        pytest.param(["--client-operations", '{"/paths/~1pets/post": {"name": "add"}}'], id="cli-table"),
        pytest.param(["--client-operations", "{}"], id="cli-empty-table"),
        pytest.param(["--profile", "elsewhere"], id="profile-output"),
        pytest.param(["--profile", "elsewhere", "--client-output", "service"], id="cli-output"),
    ],
)
def test_client_cli_precedence(
    arguments: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Take each client setting from the command line, then the profile, then the base table.

    An operation's own entry beats the global setting, and a command-line table replaces the pyproject.toml one.
    """
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, "pyproject-precedence.toml")
    run_main_with_args(arguments)
    notice = capsys.readouterr().err
    report = "".join(_methods(path, tmp_path) for path in sorted(tmp_path.glob("*/resources/pets/_sync.py")))
    assert_output(f"$ datamodel-codegen {' '.join(arguments)}\n{notice}{report}")


def test_client_cli_pyproject_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Resolve the documents of pyproject.toml tables of operation references and helpers against its directory.

    Inline JSON operation references and helpers on the command line resolve against the working directory.
    """
    project, work = tmp_path / "project", tmp_path / "project" / "work"
    work.mkdir(parents=True)
    _copy(project, "pyproject-paths.toml")
    monkeypatch.chdir(work)
    run_main_with_args([])
    notices = capsys.readouterr().err
    helpers = (
        (CLI / "protocols.json")
        .read_text(encoding="utf-8")
        .replace(
            '"operation": "/paths/~1pets/get"',
            '"operation": {"pointer": "/paths/~1pets/get", "document": "../options.yaml"}',
        )
    )
    run_main_with_args(
        [
            *("--client-output", "service", "--client-protocols", helpers),
            *("--client-operations", '{"../options.yaml#/paths/~1pets/get": {"name": "find_pets"}}'),
        ],
    )
    notices += capsys.readouterr().err
    packages = sorted(path.parents[1] for path in tmp_path.rglob("protocols/_helpers.py"))
    assert_output(
        notices.replace(project.as_posix(), "<project>")
        + "".join(_methods(path / "resources" / "pets" / "_sync.py", tmp_path) for path in packages),
    )


def test_client_cli_pyproject_protocols_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read a helper file pyproject.toml names relative to its directory, like the same file on the command line."""
    project, work = tmp_path / "project", tmp_path / "project" / "work"
    work.mkdir(parents=True)
    _copy(project, "pyproject-protocols.toml")
    monkeypatch.chdir(work)
    run_main_with_args([])
    assert_output(
        capsys.readouterr().err.replace(project.as_posix(), "<project>"),
    )
    assert_output(
        (project / "client" / "protocols" / "_helpers.py").read_text(encoding="utf-8"), name="helpers", suffix=".py"
    )


def _json_files(root: Path, *pyproject: str) -> None:
    """Copy the JSON files that name options.yaml as their sibling, and the document, into a directory of a root.

    One more helper file names its missing document by an absolute path.
    """
    shutil.copytree(CLI / "json-files", directory := root / "api")
    shutil.copy2(CLI / "options.yaml", directory / "options.yaml")
    helpers = json.loads((directory / "unresolved.json").read_text(encoding="utf-8"))
    helpers["pets.all"]["operation"]["document"] = (directory.resolve() / "missing.yaml").as_posix()
    (directory / "absolute.json").write_text(json.dumps({"pets.all": helpers["pets.all"]}), encoding="utf-8")
    for name in pyproject:
        shutil.copy2(CLI / name, root / "pyproject.toml")


@pytest.mark.parametrize(
    ("pyproject", "arguments"),
    [
        (
            [],
            [
                *("--input", "{project}/api/options.yaml", "--input-file-type", "openapi", *OPTIONS),
                *("--output", "{project}/models.py", "--generate-client", "httpx2", *PACKAGES),
                *("--client-output", "{project}/client", "--client-protocols", "{project}/api/protocols.json"),
                *("--client-operations", "{project}/api/operations.json"),
            ],
        ),
        (
            [],
            [
                *("--input", "../api/options.yaml", "--input-file-type", "openapi", *OPTIONS),
                *("--output", "../models.py", "--generate-client", "httpx2", *PACKAGES),
                *("--client-output", "../client", "--client-protocols", "../api/protocols.json"),
                *("--client-operations", "../api/operations.json"),
            ],
        ),
        (["pyproject-json-files.toml"], []),
        (["pyproject-json-files-jobs.toml"], ["--job", "client"]),
    ],
    ids=["absolute", "relative", "pyproject", "job"],
)
def test_client_cli_json_file_documents(
    pyproject: list[str],
    arguments: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Resolve the documents that a JSON file of helpers or operations names against the file's directory.

    The file is an option with an absolute or a relative path, or a key of pyproject.toml or of one of its jobs.
    """
    project, work = tmp_path / "project", tmp_path / "project" / "work"
    work.mkdir(parents=True)
    _json_files(project, *pyproject)
    monkeypatch.chdir(work)
    run_main_with_args([argument.format(project=project) for argument in arguments])
    assert_output(
        capsys.readouterr().err.replace(project.as_posix(), "<project>"),
        name="notice",
    )
    assert_output((project / "client" / "protocols" / "_helpers.py").read_text(encoding="utf-8"), suffix=".py")
    assert_output(_methods(project / SYNC, tmp_path), name="documents")


@pytest.mark.parametrize(
    ("name", "option"),
    [
        ("unresolved", "--client-protocols"),
        ("absolute", "--client-protocols"),
        ("list", "--client-protocols"),
        ("unresolved-operations", "--client-operations"),
    ],
)
def test_client_cli_json_file_errors(
    name: str, option: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Name the file that a document of a helper or operations file resolved to, an absolute one once.

    A helper file that holds no object is refused like the same inline JSON.
    """
    monkeypatch.chdir(tmp_path)
    _json_files(tmp_path)
    run_main_and_assert(
        input_path=Path("api/options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, option, f"api/{name}.json"],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(
        capsys.readouterr().err.replace(tmp_path.resolve().as_posix(), "<root>"),
    )


def test_client_cli_generate_pyproject_config(capsys: pytest.CaptureFixture[str]) -> None:
    """Print the client options of a command line as [tool.datamodel-codegen] keys, like model options."""
    run_main_with_args(
        [
            *("--input", "options.yaml", "--output", "models.py", *CLIENT),
            *("--client-signature-style", "unpack", "--client-body-arguments", "both"),
            *("--client-resource-names", '{"pets": "animals"}', "--client-protocols", "protocols.json"),
            *("--client-operations", '{"/paths/~1pets/get": {"name": "list_all"}}'),
            *("--client-default-base-url", "https://api.example.com/v1"),
            *("--client-server-base-url", "https://api.example.com/"),
            "--generate-pyproject-config",
        ],
        capsys=capsys,
        derived_stdout=True,
    )


def test_client_cli_generate_cli_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Print the client keys of pyproject.toml as command-line options, like model keys."""
    monkeypatch.chdir(tmp_path)
    shutil.copy2(CLI / "pyproject-configured.toml", tmp_path / "pyproject.toml")
    run_main_with_args(["--generate-cli-command"], capsys=capsys, derived_stdout=True)


def test_client_cli_ignore_pyproject(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Generate only the models when --ignore-pyproject leaves out the client pyproject.toml selects."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, "--ignore-pyproject"],
        copy_files=_inputs(tmp_path, "pyproject-client.toml"),
        file_should_not_exist=tmp_path / "client",
    )


def test_client_cli_unselected_pyproject(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore client settings that only pyproject.toml holds while no client is selected."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        (CLI / "pyproject-configured.toml").read_text(encoding="utf-8").replace('generate-client = "httpx2"\n', ""),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=OPTIONS,
        copy_files=_inputs(tmp_path),
        file_should_not_exist=tmp_path / "client",
    )


@pytest.mark.parametrize(
    ("pyproject", "arguments", "written", "unwritten"),
    [
        ("pyproject-server.toml", CLIENT, "client", "server"),
        (
            "pyproject-client.toml",
            ["--generate-server", "fastapi", "--server-output", "server", "--server-package", "server"],
            "server",
            "client",
        ),
    ],
    ids=["client-over-server", "server-over-client"],
)
def test_client_cli_selector_replaces_pyproject(
    pyproject: str,
    arguments: list[str],
    written: str,
    unwritten: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Generate the target the command line selects instead of the one pyproject.toml selects."""
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, pyproject)
    run_main_with_args(
        [*arguments, "--server-model-package", "models"] if written == "server" else arguments, capsys=capsys
    )
    assert_output(
        f"{written} {(tmp_path / written).is_dir()}\n{unwritten} {(tmp_path / unwritten).exists()}\n",
    )


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ([*OPTIONS, "--client-signature-style", "unpack"], "--client-signature-style requires --generate-client"),
        (
            [*OPTIONS, *PACKAGES, "--client-protocols", "{}"],
            "--client-package, --client-model-package and --client-protocols require --generate-client",
        ),
        (
            [*OPTIONS, "--generate-server", "fastapi", "--client-output", "client"],
            "--client-output requires --generate-client",
        ),
        (
            [*OPTIONS, "--generate-client", "httpx2"],
            "--generate-client requires --client-output, --client-package and --client-model-package",
        ),
        (
            [*OPTIONS, "--generate-client", "httpx2", "--client-package", "client"],
            "--generate-client requires --client-output and --client-model-package",
        ),
        (
            [*OPTIONS, *CLIENT, "--server-layout", "single"],
            "--server-layout requires --generate-server",
        ),
        (
            [*OPTIONS, *CLIENT, "--input-file-type", "jsonschema"],
            "--generate-client requires --input-file-type openapi or asyncapi, not jsonschema",
        ),
        (
            [*OPTIONS, *CLIENT, "--client-asyncapi-perspective", "client"],
            "--client-asyncapi-perspective requires --input-file-type asyncapi",
        ),
        (
            [*OPTIONS, *CLIENT, "--input-file-type", "asyncapi", "--client-protocols", "{}"],
            "--client-protocols cannot be used with --input-file-type asyncapi, whose channels the client opens",
        ),
        (
            [
                *OPTIONS,
                "--input-file-type",
                "asyncapi",
                *("--generate-server", "fastapi", "--server-output", "server", "--server-package", "server"),
                *("--server-model-package", "models"),
            ],
            "--generate-server requires --input-file-type openapi, not asyncapi",
        ),
        (
            [*OPTIONS, *CLIENT, "--input-file-type", "asyncapi", "--client-tools", "functions"],
            "--client-tools cannot be used with --input-file-type asyncapi, whose channels are sessions, not calls",
        ),
        (
            [*OPTIONS, *CLIENT, "--output-model-type", "dataclasses.dataclass", "--client-tools", "functions"],
            "--client-tools requires --output-model-type pydantic_v2.BaseModel or pydantic_v2.dataclass",
        ),
    ],
    ids=[
        "client-option",
        "client-options",
        "server-selected",
        "no-client-settings",
        "missing-settings",
        "server-option",
        "input-file-type",
        "asyncapi-perspective-openapi",
        "asyncapi-protocols",
        "asyncapi-server",
        "tools-asyncapi",
        "tools-backend",
    ],
)
def test_client_cli_usage(
    arguments: list[str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refuse client options without the client, and a client without the settings it requires."""
    run_main_and_assert(
        input_path=CLI / "options.yaml",
        output_path=tmp_path / "models.py",
        input_file_type="openapi",
        extra_args=arguments,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"Error: {message}\n",
        output_should_not_exist=True,
    )


def test_client_cli_both_selectors(capsys: pytest.CaptureFixture[str]) -> None:
    """Refuse a command line that selects the server and the client together."""
    run_main_with_system_exit(
        ["--input", "options.yaml", "--output", "models.py", "--generate-server", "fastapi", *CLIENT],
        expected_code=2,
        capsys=capsys,
        expected_stderr_contains="argument --generate-client: not allowed with argument --generate-server\n",
    )


@pytest.mark.parametrize(
    ("pyproject", "stderr"),
    [
        (
            "pyproject-both.toml",
            "--generate-server and --generate-client cannot be used together\n",
        ),
        ("pyproject-bogus.toml", "Invalid configuration: 1 validation error for Config\nclient_signature_style\n"),
        ("pyproject-invalid.toml", "Invalid --client-protocols: Input should be a valid dictionary\n"),
    ],
    ids=["both", "unselected", "protocols"],
)
def test_client_cli_invalid_pyproject(
    pyproject: str, stderr: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse invalid client keys of pyproject.toml like invalid model keys, and both targets selected together."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=OPTIONS,
        copy_files=_inputs(tmp_path, pyproject),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=stderr,
        output_should_not_exist=True,
    )


def _payload(result: dict[str, Any], root: Path) -> list[str]:
    """Describe a generation payload, its target, and whether each file it reports matches the published file.

    The copied runtime modules are reported together.
    """
    matches = {item["path"]: item["content"] == (root / item["path"]).read_text("utf-8") for item in result["files"]}
    runtime = [matched for path, matched in matches.items() if "_runtime" in Path(path).parts]
    return [
        f"kind {result['kind']}; output {result['output']}",
        f"target {json.dumps(result['target'])}",
        *(
            f"file {path}; matches published {matched}"
            for path, matched in matches.items()
            if "_runtime" not in Path(path).parts
        ),
        f"runtime files match published {bool(runtime) and all(runtime)}",
    ]


def test_client_cli_generation_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report a client run, alone and as a job next to a server job, with the payload of a server run."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--output-format", "json"],
        copy_files=_inputs(tmp_path, "pyproject-shared-models-jobs.toml"),
    )
    single = capsys.readouterr()
    lines = [
        "$ datamodel-codegen --generate-client httpx2 --output-format json",
        *_payload(json.loads(single.out), tmp_path),
    ]
    run_main_with_args(["--all-jobs", "--output-format", "json"])
    jobs = capsys.readouterr()
    lines.append("$ datamodel-codegen --all-jobs --output-format json")
    for job in json.loads(jobs.out)["jobs"]:
        lines.extend((f"job {job['name']}", *_payload(job["result"], tmp_path)))
    assert_output(single.err, name="notice")
    assert_output(jobs.err, name="jobs_notice")
    assert_output("\n".join(lines).replace(Path.cwd().as_posix(), "<root>") + "\n", name="payload")


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["--target-pydantic-version", "2.14", "--use-missing-sentinel"], id="target-2.14-missing"),
        pytest.param(["--target-pydantic-version", "2.14"], id="target-2.14"),
        pytest.param(["--output-model-type", "pydantic_v2.dataclass", *MISSING], id="dataclass-missing"),
        pytest.param(
            [
                *("--target-pydantic-version", "2", "--output-model-type", "msgspec.Struct"),
                *("--use-msgspec-tagged-unions", "--use-msgspec-nullable-enum-alias"),
            ],
            id="target-2-msgspec",
        ),
        pytest.param(
            ["--target-pydantic-version", "2", "--output-model-type", "dataclasses.dataclass"], id="target-2-dataclass"
        ),
        pytest.param(
            ["--target-pydantic-version", "2", "--output-model-type", "typing.TypedDict"], id="target-2-typed-dict"
        ),
    ],
)
def test_client_cli_pydantic_dependency(
    arguments: list[str],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Print and document the pydantic requirement that the pydantic imports of the models need.

    A backend without pydantic prints no pydantic requirement, so it accepts any target pydantic version.
    """
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=_inputs(tmp_path),
        skip_code_validation=True,
    )
    models = Path("models.py").read_text(encoding="utf-8").splitlines(keepends=True)
    readme = Path("client", "README.md").read_text(encoding="utf-8").splitlines(keepends=True)
    assert_output(
        "".join((
            capsys.readouterr().err,
            *(line for line in models if "MISSING" in line and "import" in line),
            *(line for line in readme if "pydantic>=" in line),
        )),
    )


@pytest.mark.parametrize("client", [[], CLIENT], ids=["models", "client"])
@pytest.mark.parametrize(
    "options",
    [
        [],
        ["--output-model-type", "pydantic_v2.dataclass"],
    ],
    ids=["missing-sentinel", "dataclass-missing-sentinel"],
)
def test_client_cli_missing_sentinel_models_as_given(
    client: list[str], options: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the models a model-only run writes when they use MISSING, which a client needs a 2.14 target for."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *MISSING, *options, *client],
        copy_files=_inputs(tmp_path),
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["--target-pydantic-version", "2"],
        ["--target-pydantic-version", "2.11", "--check"],
        ["--target-pydantic-version", "2.12", "--output-format", "json"],
    ],
    ids=["2", "2.11-check", "2.12-json"],
)
def test_client_cli_target_pydantic(
    arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client generation whose explicit target pydantic version is older than the pydantic it requires."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Error: --target-pydantic-version: The client target needs a target pydantic version of 2.14 or later; "
            "leave it unset or use '2.14'\n"
        ),
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["--target-pydantic-version", "2"],
        ["--target-pydantic-version", "2.11"],
        ["--target-pydantic-version", "2.12"],
        ["--output-model-type", "pydantic_v2.dataclass", "--target-pydantic-version", "2.11"],
        ["--output-model-type", "pydantic_v2.dataclass", "--target-pydantic-version", "2.11", "--check"],
    ],
    ids=["2", "2.11", "2.12", "dataclass-2.11", "dataclass-2.11-check"],
)
def test_client_cli_missing_sentinel_target(
    arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client whose models use MISSING with a given target pydantic version that cannot import it.

    The models stay those of a model-only run, which imports MISSING from pydantic for that target only. A target
    older than the sentinel's own minimum gets the same message, so that one change fixes the run.
    """
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--use-missing-sentinel", *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=SENTINEL_TARGET,
        output_should_not_exist=True,
    )


def test_client_cli_missing_sentinel_target_pyproject(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse the sentinel and a target pydantic version from pyproject.toml as from the command line."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.datamodel-codegen]\nuse-missing-sentinel = true\ntarget-pydantic-version = "2.11"\n', encoding="utf-8"
    )
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=SENTINEL_TARGET,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    "backend",
    [
        ["msgspec.Struct", "--use-msgspec-tagged-unions", "--use-msgspec-nullable-enum-alias"],
        ["dataclasses.dataclass"],
        ["typing.TypedDict"],
    ],
    ids=["msgspec.Struct", "dataclasses.dataclass", "typing.TypedDict"],
)
def test_client_cli_missing_sentinel_backend(
    backend: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse the sentinel for a backend without pydantic as a model-only run does, whatever the target says."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--output-model-type", *backend, "--use-missing-sentinel"],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Error: `--use-missing-sentinel` is only supported for `--output-model-type pydantic_v2.BaseModel` or "
            "`pydantic_v2.dataclass`\n"
        ),
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    "arguments",
    [[], ["--target-pydantic-version", "2.14"], ["--target-pydantic-version", "2"]],
    ids=["unset", "2.14", "2"],
)
def test_client_cli_dataclass_missing_sentinel(
    arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client of Pydantic dataclasses whose pyproject.toml turns --use-missing-sentinel off.

    The sentinel tells unset members from None; the message names the target pydantic version it needs as well.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.datamodel-codegen]\nuse-missing-sentinel = false\n", encoding="utf-8"
    )
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--output-model-type", "pydantic_v2.dataclass", *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Error: The client target needs --use-missing-sentinel with --target-pydantic-version 2.14 for "
            "'pydantic_v2.dataclass' models, whose fields cannot tell an unset member from None\n"
        ),
        output_should_not_exist=True,
    )


_MSGSPEC_TAGGED_UNIONS = (
    "The client target needs --use-msgspec-tagged-unions for 'msgspec.Struct' models, so that their discriminated "
    "unions can be decoded"
)
_MSGSPEC_NULLABLE_ENUM_ALIAS = (
    "The client target needs --use-msgspec-nullable-enum-alias for 'msgspec.Struct' models, so that their enums that "
    "list null can be decoded"
)


@pytest.mark.parametrize(
    ("keys", "missing"),
    [
        (
            ["use-msgspec-tagged-unions", "use-msgspec-nullable-enum-alias"],
            f"{_MSGSPEC_TAGGED_UNIONS}; {_MSGSPEC_NULLABLE_ENUM_ALIAS}",
        ),
        (["use-msgspec-tagged-unions"], _MSGSPEC_TAGGED_UNIONS),
        (["use-msgspec-nullable-enum-alias"], _MSGSPEC_NULLABLE_ENUM_ALIAS),
    ],
    ids=["both", "tagged-unions", "nullable-enum-alias"],
)
def test_client_cli_msgspec_options(
    keys: list[str],
    missing: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse a client of msgspec structs whose pyproject.toml turns off the options that let msgspec decode them.

    The message names every one turned off; the target sets one left unset.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.datamodel-codegen]\n" + "".join(f"{key} = false\n" for key in keys), encoding="utf-8"
    )
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, "--output-model-type", "msgspec.Struct"],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"Error: {missing}\n",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("arguments", "stderr"),
    [
        (["--watch", "--check"], "Error: --watch and --check cannot be used together\n"),
        (
            ["--update-lock", "--lockfile", "client/api.lock"],
            "Remote lock for 'command' ({lock}) overlaps client output for 'command': {client}\n",
        ),
    ],
    ids=["watch", "lock-in-client-output"],
)
def test_client_cli_conflicts(
    arguments: list[str],
    stderr: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse the model mode conflicts, and a remote lock inside the client output, as for the server."""
    monkeypatch.chdir(tmp_path)
    root = tmp_path.resolve()
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=stderr.format(lock=root / "client" / "api.lock", client=root / "client"),
        output_should_not_exist=True,
    )


def test_client_cli_job(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the models and the package of a client job as a single run does, check them, then check a drift."""
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, "pyproject-jobs.toml")
    run_main_with_args(["--job", "client"])
    assert_output(capsys.readouterr().err, name="stderr")
    assert_output((tmp_path / "models.py").read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output((tmp_path / SYNC).read_text(encoding="utf-8"), name="client", suffix=".py")
    run_main_with_args(["--job", "client", "--check"], capsys=capsys, assert_no_stderr=True)
    (tmp_path / SYNC).write_text("# edited\n", encoding="utf-8")
    run_main_with_args(
        ["--all-jobs", "--check"],
        expected_exit=Exit.DIFF,
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


def test_client_cli_shadowed_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Report a client module beside a package of its name, on the run that writes it and on an unchanged one.

    --check, which writes nothing, reports none.
    """
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path)
    (package := tmp_path / SYNC.removesuffix(".py")).mkdir(parents=True)
    (package / "__init__.py").touch()
    lines = []
    for run, options, expected_exit in (
        ("first", [], Exit.OK),
        ("unchanged", [], Exit.OK),
        ("check", ["--check"], Exit.DIFF),
    ):
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter("always", UserWarning)
            run_main_with_args(["--input", "options.yaml", *DOC_OPTIONS, *options], expected_exit=expected_exit)
        lines.append(f"# {run} run")
        lines.extend(
            f"{item.category.__name__}: {str(item.message).replace(tmp_path.as_posix(), '<root>')}" for item in recorded
        )
    assert_output("\n".join(lines) + "\n")


@pytest.mark.parametrize(
    "option",
    [[], ["--check"], ["--diff-against", str(DATA / "openapi" / "modular.yaml")]],
    ids=["write", "check", "diff"],
)
def test_client_cli_models_package_onto_a_file(
    option: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a models package whose output is an existing file, as a model run does, and write nothing (#4497).

    --diff-against reads no destination, so it compares the two inputs instead.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "models").write_text("kept = 1\n", encoding="utf-8")
    compares = bool(option) and option[0] == "--diff-against"
    run_main_and_assert(
        input_path=DATA / "openapi" / "modular.yaml",
        output_path=Path("models"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *option],
        expected_exit=Exit.OK if compares else Exit.ERROR,
        capsys=capsys,
        expected_stderr=None if compares else "Error: Modular references require an output directory, not a file\n",
        assert_no_stderr=compares,
    )
    assert_output(
        "".join(
            f"{path.relative_to(tmp_path).as_posix()}: {path.read_text(encoding='utf-8')}"
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        )
    )


def test_client_cli_leftover_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Warn on each run that leaves the modules of a removed resource in place, which a check lists as extra.

    A first run and a check warn about nothing. As an error, the warning stops the run, like any Python warning.
    """
    monkeypatch.chdir(tmp_path)
    for name in ("v1.yaml", "v2.yaml"):
        shutil.copy2(SOURCE / "regeneration" / name, name)
    lines = []
    for run, document, options, action, expected_exit in (
        ("first", "v1.yaml", [], "always", Exit.OK),
        ("changed", "v2.yaml", [], "always", Exit.OK),
        ("json", "v2.yaml", ["--output-format", "json"], "always", Exit.OK),
        ("check", "v2.yaml", ["--check"], "always", Exit.DIFF),
        ("error", "v2.yaml", [], "error", Exit.ERROR),
    ):
        with warnings.catch_warnings(record=True) as recorded:
            warnings.simplefilter(action, LeftoverFilesWarning)
            run_main_with_args(["--input", document, *DOC_OPTIONS, *options], expected_exit=expected_exit)
        captured = capsys.readouterr()
        lines.append(f"# {run} run")
        lines.extend(f"{item.category.__name__}: {item.message}" for item in recorded)
        lines.extend(
            line
            for line in (captured.out + captured.err).splitlines()
            if line.startswith(("EXTRA", "datamodel_code_generator.LeftoverFilesWarning"))
        )
    assert_output("\n".join(lines) + "\n")


def test_client_cli_leftover_files_jobs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Warn once for each job of a batch about the files its own package holds, not those beside or inside another.

    Files that are not Python modules, and those of a `__pycache__` directory, are not reported, as in a check: the
    README that earlier development builds wrote into `_generated_docs/` stays unreported.
    """
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, "pyproject-shared-models-jobs.toml")
    run_main_with_args(["--all-jobs"])
    names = ("old.py", "server/old.py", "server/notes.md", "client/old.py", "client/__pycache__/old.py")
    for name in (*names, "client/_generated_docs/README.md"):
        (path := tmp_path / name).parent.mkdir(exist_ok=True)
        path.touch()
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_with_args(["--all-jobs"])
    assert_output(
        "".join(f"{item.category.__name__}: {item.message}\n" for item in recorded),
    )


def test_client_cli_shared_models_jobs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the models a server job and a client job share once, next to the package of each job, then check them."""
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, "pyproject-shared-models-jobs.toml")
    run_main_with_args(["--all-jobs"])
    assert_output(capsys.readouterr().err, name="stderr")
    assert_output((tmp_path / "models.py").read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output((tmp_path / SYNC).read_text(encoding="utf-8"), name="client", suffix=".py")
    assert_output((tmp_path / "server" / "services.py").read_text(encoding="utf-8"), name="server", suffix=".py")
    run_main_with_args(["--all-jobs", "--check"], capsys=capsys, assert_no_stderr=True)


@pytest.mark.parametrize(
    ("pyproject", "arguments", "stderr"),
    [
        (
            "pyproject-jobs.toml",
            ["--all-jobs", "--watch", "--check"],
            "Error: --watch and --check cannot be used together\n",
        ),
        (
            "pyproject-model-jobs.toml",
            ["--all-jobs", "--client-body-arguments", "both"],
            "Error: --client-body-arguments requires --generate-client\n",
        ),
        (
            "pyproject-overlap-jobs.toml",
            ["--all-jobs"],
            "Jobs 'models' (output: {schemas}) and 'client' (client output: {client}) have overlapping output paths\n",
        ),
        (
            "pyproject-differing-models-jobs.toml",
            ["--all-jobs"],
            "Error: could not publish batch output: {shared}: Jobs 'server' and 'client' generate different models\n",
        ),
        (
            "pyproject-jobs.toml",
            ["--all-jobs", "--update-lock", "--lockfile", "client/py.typed"],
            "Remote lock for 'client' ({lock}) overlaps client output for 'client': {client}\n",
        ),
    ],
    ids=["watch", "model-job-client-option", "overlap", "differing-models", "lock-in-client-output"],
)
def test_client_cli_jobs(
    pyproject: str,
    arguments: list[str],
    stderr: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse what a client job cannot honor, as for a server job, writing nothing.

    A server job and a client job can share a models output, which they must generate identically.
    """
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, pyproject)
    root = tmp_path.resolve()
    run_main_with_args(
        arguments,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=stderr.format(
            schemas=root / "client" / "schemas.py",
            client=root / "client",
            shared=(Path.cwd() / "models.py").as_posix(),
            lock=root / "client" / "py.typed",
        ),
    )
    assert_output("".join(f"{path.name}\n" for path in sorted(tmp_path.iterdir())))


def test_client_cli_api_scope_required(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client whose model options leave out the api scope, instead of adding it to the models."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, "--openapi-scopes", "schemas", *CLIENT],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr="Error: --generate-client requires --openapi-scopes to include api\n",
        file_should_not_exist=[tmp_path / "models.py", tmp_path / "client"],
    )


def test_client_cli_strict_date_time_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client whose models hold a strict date or time type, which its text values cannot satisfy."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, "--strict-types", "date", *CLIENT],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Error: --strict-types date is not supported with --generate-client: the generated client reads "
            "date and time values from text, which strict mode rejects\n"
        ),
        file_should_not_exist=[tmp_path / "models.py", tmp_path / "client"],
    )


def test_client_cli_model_output_required(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse a client without a model output, instead of writing the package alone."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr="Error: The client target needs --output\n",
        file_should_not_exist=tmp_path / "client",
    )


@pytest.mark.parametrize(
    ("arguments", "stderr"),
    [
        (["--client-operations", '"all"'], "Invalid --client-operations: Input should be a valid dictionary"),
        (
            ["--client-operations", '{"/paths/~1pets/get": "list_all"}'],
            "Invalid --client-operations: /paths/~1pets/get: Input should be a valid dictionary",
        ),
        (
            ["--client-resource-names", '{"pets": 1}'],
            "Invalid --client-resource-names: pets: Input should be a valid string",
        ),
        (
            ["--client-protocols", "missing.json"],
            "Invalid JSON for --client-protocols: Expecting value: line 1 column 1 (char 0)",
        ),
        (["--client-protocols", "[]"], "Invalid --client-protocols: Input should be a valid dictionary"),
        (
            ["--client-protocols", "[" * 65 + "]" * 65],
            "Invalid JSON for --client-protocols: nests collections deeper than 64 levels",
        ),
        (
            ["--client-protocols", str(SOURCE / "protocols" / "not-json.json")],
            "Invalid JSON for --client-protocols: Expecting ',' delimiter: line 1 column 17 (char 16)",
        ),
        (
            ["--client-protocols", str(SOURCE / "protocols" / "deep-huge.json")],
            "Invalid JSON for --client-protocols: nests collections deeper than 64 levels",
        ),
    ],
    ids=[
        "operations",
        "operation",
        "resource-names",
        "protocols-file",
        "protocols-object",
        "protocols-depth",
        "protocols-not-json",
        "protocols-depth-file",
    ],
)
def test_client_cli_json_errors(
    arguments: list[str],
    stderr: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse a JSON client option whose value does not have the documented shape, like a JSON model option."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"{stderr}\n",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(
            [
                "--client-operations",
                (
                    '{"/paths/~1pets/get": {"label": "pets", "runtime": {"retry": true}}, '
                    '"/paths/~1pets/post": {"parameter_names": {"limit": "size"}}, '
                    '"#/paths/~1pets/get": {"parameter_names": ["limit"]}, '
                    '"other.yaml#/paths/~1pets/get": {"body_field_names": {"application/json": "tag"}}, '
                    '"/paths/~1cats/get": {"runtime": {"idempotency": {"header": "Key"}}}, '
                    '"/paths/~1dogs/get": {"runtime": "fast"}, '
                    '"/paths/~1owls/get": {"runtime": null}, '
                    '"/paths/~1bats/get": {"parameter_names": null}, '
                    '"/paths/~1apes/get": {"body_field_names": null}}'
                ),
            ],
            id="operations",
        ),
        pytest.param(
            [
                *("--client-resource-names", '{"pets": "Pets"}', "--client-default-base-url", "ftp://example.com"),
                "--client-operations",
                (
                    '{"/paths/~1pets/get": {"name": "List", "parameter_names": {"query:limit": "page size"}, '
                    '"runtime": {"success_statuses": [200], "accepted_content_encodings": ["br"]}}, '
                    '"/paths/~1pets/post": {"body_field_names": {"application/json": {"tag": "pet_tag"}}, '
                    '"runtime": {"idempotency": {"header_name": "bad name"}, "success_statuses": "302"}}}'
                ),
            ],
            id="values",
        ),
        pytest.param(
            [
                *("--client-protocols", '{"pets.all": {"kind": "pagination"}, "Bad": {"kind": "teleport"}}'),
                *("--client-operations", '{"/paths/~1pets/get": {"name": "list_all"}}'),
            ],
            id="protocols",
        ),
        pytest.param(
            [
                "--client-operations",
                '{"/paths/~1cats/get": {"name": "list_cats"}, "other.yaml#/paths/~1pets/get": {"name": "list_all"}}',
            ],
            id="references",
        ),
    ],
)
def test_client_cli_setting_errors(
    arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report every client setting the client cannot use, before any file is written."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("options.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=_inputs(tmp_path),
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(
        capsys.readouterr().err.replace(tmp_path.resolve().as_posix(), "<root>"),
    )


@pytest.mark.parametrize("form", ["pyproject", "options"])
def test_client_cli_member_types(
    form: str, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report each wrong-typed member of an operation's settings, from pyproject.toml tables or the same options."""
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path, *(["pyproject-types.toml"] if form == "pyproject" else []))
    run_main_with_args(
        [] if form == "pyproject" else client_cli_arguments(CLI / "pyproject-types.toml"), expected_exit=Exit.ERROR
    )
    assert_output(capsys.readouterr().err)


@pytest.mark.parametrize(
    ("source", "arguments", "generated"),
    [
        pytest.param(
            "options.yaml",
            [],
            SYNC,
            id="generate-client",
            marks=pytest.mark.cli_doc(
                options=["--generate-client"],
                option_description="""Generate an HTTPX2 client package for the models (experimental).

`--generate-client httpx2` generates the models of an OpenAPI document as usual and, in the same run, an HTTPX2
client package at `--client-output`: a `Client` and an `AsyncClient` with a resource for each tag and a method for
each operation. The models need the `api` scope (`--openapi-scopes schemas api`) and a target Python version of 3.11
or later. Like every client setting, it can also be set in `[tool.datamodel-codegen]` of pyproject.toml, here as
`generate-client = "httpx2"`. It cannot be used with `--generate-server`.""",
                input_schema=DOC_INPUT,
                cli_args=DOC_OPTIONS,
                golden_output="api_generation/client_cli/generate.client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            [],
            SYNC,
            id="client-output",
            marks=pytest.mark.cli_doc(
                options=["--client-output"],
                option_description="""Write the client package to this directory (experimental).

`--client-output` is required with `--generate-client`. A path given on the command line is relative to the working
directory, and the `client-output` key of pyproject.toml is relative to the pyproject.toml directory, as for
`--output`.""",
                input_schema=DOC_INPUT,
                cli_args=DOC_OPTIONS,
                golden_output="api_generation/client_cli/generate.client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            [],
            SYNC,
            id="client-package",
            marks=pytest.mark.cli_doc(
                options=["--client-package"],
                option_description="""Name the import path of the client package (experimental).

`--client-package` is required with `--generate-client`. The generated README and the dependency command a
generation prints name the package by it; the package imports its own modules relatively.""",
                input_schema=DOC_INPUT,
                cli_args=DOC_OPTIONS,
                golden_output="api_generation/client_cli/generate.client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            [],
            SYNC,
            id="client-model-package",
            marks=pytest.mark.cli_doc(
                options=["--client-model-package"],
                option_description="""Name the import path of the models the client package imports (experimental).

`--client-model-package` is required with `--generate-client`, and names the module or package `--output`
generates.""",
                input_schema=DOC_INPUT,
                cli_args=DOC_OPTIONS,
                golden_output="api_generation/client_cli/generate.client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            ["--client-signature-style", "unpack"],
            SYNC,
            id="client-signature-style",
            marks=pytest.mark.cli_doc(
                options=["--client-signature-style"],
                option_description="""Declare the arguments of the operation methods (experimental).

`explicit` (the default) declares each argument as a keyword parameter; `unpack` declares
`**kwargs: Unpack[TypedDict]` with one TypedDict per overload of each operation, whose keys are the same arguments.""",
                input_schema=DOC_INPUT,
                cli_args=[*DOC_OPTIONS, "--client-signature-style", "unpack"],
                golden_output="api_generation/client_cli/options[client-signature-style].client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            ["--client-body-arguments", "both"],
            SYNC,
            id="client-body-arguments",
            marks=pytest.mark.cli_doc(
                options=["--client-body-arguments"],
                option_description="""Choose how operation methods take request bodies (experimental).

`body` (the default) takes the body as one `body` argument; `both` also takes the properties of an object body as
keyword arguments, so a call can pass either. The `body_arguments` of an operation in `--client-operations`
overrides it for that operation.""",
                input_schema=DOC_INPUT,
                cli_args=[*DOC_OPTIONS, "--client-body-arguments", "both"],
                golden_output="api_generation/client_cli/options[client-body-arguments].client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            ["--client-resource-names", '{"pets": "animals"}'],
            "client/resources/animals/_sync.py",
            id="client-resource-names",
            marks=pytest.mark.cli_doc(
                options=["--client-resource-names"],
                option_description="""Name the resources of tags (experimental).

The JSON object, inline or in a file, maps a tag to the dotted namespace of the resource its operations join, such
as `{"pets": "store.pets"}` for `client.store.pets`. Other operations join the resource of their first tag, and
operations without a tag join the resource `default`. In
pyproject.toml, `client-resource-names` is a table, and a command-line value replaces the whole table.""",
                input_schema=DOC_INPUT,
                cli_args=[*DOC_OPTIONS, "--client-resource-names", '{"pets": "animals"}'],
                golden_output="api_generation/client_cli/options[client-resource-names].client.py",
            ),
        ),
        pytest.param(
            "options.yaml",
            [
                "--client-operations",
                '{"/paths/~1pets/get": {"name": "list_all", "parameter_names": {"query:limit": "page_size"}}}',
            ],
            SYNC,
            id="client-operations",
            marks=pytest.mark.cli_doc(
                options=["--client-operations"],
                option_description="""Set the client settings of single operations (experimental).

The JSON object, inline or in a file, maps operation references to their settings. An operation reference is the
JSON pointer of the path item method, such as `/paths/~1pets/get`, optionally after a document and `#`, such as
`pets.yaml#/paths/~1pets/get`. A relative document resolves against the JSON file that holds the reference, or
without a file against the working directory, and against the pyproject.toml directory for a table. The settings are
`resource`, `name`, `parameter_names` (keyed by location and name,
such as `{"query:limit": "page_size"}`), `request_media_type`, `response_media_type`, `description`, `tool`
(`false` leaves the operation out of the tools of `--client-tools`), `body_arguments`, which overrides
`--client-body-arguments`, `body_field_names` (keyed by media type, then property,
such as `{"application/json": {"petName": "pet_name"}}`), and `runtime`: `request_id_header`, `success_statuses`,
`retry_safety`, `idempotency` (`{"header_name": "Idempotency-Key"}`), `retry_after_ms_header`,
`should_retry_header`, `auth_challenge_less_401`, and `accepted_content_encodings`. In pyproject.toml,
`client-operations` is a table, and a command-line value replaces the whole table.""",
                input_schema=DOC_INPUT,
                cli_args=[
                    *DOC_OPTIONS,
                    "--client-operations",
                    '{"/paths/~1pets/get": {"name": "list_all", "parameter_names": {"query:limit": "page_size"}}}',
                ],
                golden_output="api_generation/client_cli/options[client-operations].client.py",
            ),
        ),
        pytest.param(
            "options-unserved.yaml",
            ["--client-default-base-url", "https://api.example.com/v1"],
            "client/_operations.py",
            id="client-default-base-url",
            marks=pytest.mark.cli_doc(
                options=["--client-default-base-url"],
                option_description="""Set the server URL of operations that declare no servers (experimental).

An absolute `http` or `https` URL without userinfo, query, or fragment. Operations whose document and path declare
servers keep them.""",
                input_schema="generation_platform/client/cli/options-unserved.yaml",
                cli_args=[*DOC_OPTIONS, "--client-default-base-url", "https://api.example.com/v1"],
                golden_output="api_generation/client_cli/options[client-default-base-url].client.py",
            ),
        ),
        pytest.param(
            "options-relative.yaml",
            ["--client-server-base-url", "https://api.example.com/"],
            "client/_operations.py",
            id="client-server-base-url",
            marks=pytest.mark.cli_doc(
                options=["--client-server-base-url"],
                option_description="""Resolve relative server URLs against this base URL (experimental).

An absolute `http` or `https` URL without userinfo, query, or fragment. Without it, relative server URLs resolve
against the document's URL when it is read from one.""",
                input_schema="generation_platform/client/cli/options-relative.yaml",
                cli_args=[*DOC_OPTIONS, "--client-server-base-url", "https://api.example.com/"],
                golden_output="api_generation/client_cli/options[client-server-base-url].client.py",
            ),
        ),
        pytest.param(
            "options-deep-object.yaml",
            ["--client-deep-object-brackets"],
            "client/_operations.py",
            id="client-deep-object-brackets",
            marks=pytest.mark.cli_doc(
                options=["--client-deep-object-brackets"],
                option_description="""Write deepObject values in brackets: a[]=v, a=v, a[k][k]=v (experimental).

OpenAPI defines `style: deepObject` for objects of scalars alone, so an operation whose deepObject query parameter, or
member of an `application/x-www-form-urlencoded` body, takes an array, a scalar, a nested object or a union of a
scalar and an object is left out with a warning. With this option the client writes such values in the bracket form:
an array of scalars as `name[]=value` for each item, such as `expand[]=a&expand[]=b`, a scalar as `name=value`, the
members of objects as `name[key]=value` at any depth, such as `shipping[address][city]=Paris`, and an array of objects
by index, such as `items[0][price]=p_1`, with the brackets percent-encoded as those of an object's `name[key]` pairs
are. A value that may be a scalar or an object or array is written as the one a call gives: `created=5` or
`created[gt]=5`, and an empty string as `metadata=`. Arrays of arrays, recursive values, and unions whose members a
value does not tell apart stay left out. `--no-client-deep-object-brackets` turns off the
`client-deep-object-brackets` key of pyproject.toml.""",
                input_schema="generation_platform/client/cli/options-deep-object.yaml",
                cli_args=[*DOC_OPTIONS, "--client-deep-object-brackets"],
                golden_output="api_generation/client_cli/options[client-deep-object-brackets].client.py",
            ),
        ),
        pytest.param(
            "options-described.yaml",
            ["--client-describe-arguments"],
            SYNC,
            id="client-describe-arguments",
            marks=pytest.mark.cli_doc(
                options=["--client-describe-arguments"],
                option_description="""Document each operation's arguments, responses and route (experimental).

An operation method's docstring is its route, or with `--use-schema-description` the operation's summary and
description. This option adds an `Args:` section with each parameter's deprecation and description (the parameter's
own, else its schema's, as `--generate-server` documents it), its wire name when it differs from the
argument's, the request body's description (its own, else its schema's), and each body field
`--client-body-arguments both` takes as an argument; a `Returns:` section with the description of each success
response and its schema, `default` only when no other success response is declared; and, when the docstring does not
already start with the route, the route as an `HTTP:` line.
With `--client-tools`, the JSON schema of each tool argument takes its parameter's description too, which agents
read when they choose arguments; `--untrusted-input` leaves it out. `--no-client-describe-arguments` turns off the
`client-describe-arguments` key of pyproject.toml.""",
                input_schema="generation_platform/client/cli/options-described.yaml",
                cli_args=[*DOC_OPTIONS, "--use-schema-description", "--client-describe-arguments"],
                golden_output="api_generation/client_cli/options[client-describe-arguments-schema-description].client.py",
            ),
        ),
        pytest.param(
            "options-described.yaml",
            ["--use-schema-description", "--client-describe-arguments"],
            SYNC,
            id="client-describe-arguments-schema-description",
        ),
        pytest.param(
            "options-described.yaml",
            ["--client-describe-arguments", "--client-tools", "functions"],
            "client/_generated/tools.py",
            id="client-describe-arguments-tools",
        ),
        pytest.param(
            "options-described.yaml",
            ["--client-describe-arguments", "--client-body-arguments", "both"],
            SYNC,
            id="client-describe-arguments-body-fields",
        ),
        pytest.param(
            "options-described-reuse.yaml",
            [
                "--client-describe-arguments",
                "--client-body-arguments",
                "both",
                "--output-model-type",
                "dataclasses.dataclass",
                "--reuse-model",
            ],
            "client/resources/default/_sync.py",
            id="client-describe-arguments-reuse-model",
        ),
        pytest.param(
            "options.yaml",
            ["--client-protocols", "protocols.json"],
            "client/protocols/_helpers.py",
            id="client-protocols",
            marks=pytest.mark.cli_doc(
                options=["--client-protocols"],
                option_description="""Declare the protocol helpers of the client package (experimental).

The JSON object, inline or in a file, maps each helper's name to the definition of a pagination, polling, stream,
WebSocket, cache, upload, or webhook helper, as the Python client guide describes. Relative documents that its
references name resolve against the directory of the JSON file that holds them, on the command line and for the
`client-protocols` key alike. For inline JSON they resolve against the working directory, and for a table of the
`client-protocols` key against the pyproject.toml directory.""",
                input_schema=DOC_INPUT,
                cli_args=[*DOC_OPTIONS, "--client-protocols", "protocols.json"],
                golden_output="api_generation/client_cli/options[client-protocols].client.py",
            ),
        ),
    ],
)
def test_client_cli_options(
    source: str, arguments: list[str], generated: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the client file each client option changes."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path(source),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[*OPTIONS, *CLIENT, *arguments],
        copy_files=[(CLI / source, tmp_path / source), (CLI / "protocols.json", tmp_path / "protocols.json")],
    )
    assert_output((tmp_path / generated).read_text(encoding="utf-8"), name="client", suffix=".py")


@pytest.mark.cli_doc(
    options=["--client-asyncapi-perspective"],
    option_description="""Read an AsyncAPI document as its server's or its client's (experimental).

With `--input-file-type asyncapi`, `--generate-client` opens each channel of a `ws` or `wss` server as
`client.<channel>.connect(...)`, a WebSocket session that sends one message type and receives another. `server` (the
default) reads the document as the server's, as the AsyncAPI operations define it: the client sends what the server
receives (AsyncAPI 2 `publish`, AsyncAPI 3 `action: receive`) and receives what it sends (`subscribe`,
`action: send`). `client` reads the document as the client's and swaps the two. A server-sent event channel, which
`client.<channel>.open(...)` opens, flows from the server only, so the client receives each of its messages whichever
the option says. Other input types refuse the option.""",
    input_schema="generation_platform/client/asyncapi-market-v3.yaml",
    cli_args=[
        *("--input-file-type", "asyncapi", "--output", "models.py"),
        *ASYNCAPI_OPTIONS,
        *CLIENT,
        *("--client-asyncapi-perspective", "client"),
    ],
    golden_output="api_generation/client_cli/asyncapi_perspective.plans.py",
)
def test_client_cli_asyncapi_perspective(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Swap the messages a client of an AsyncAPI document sends and receives under the client perspective."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=Path("asyncapi.yaml"),
        output_path=Path("models.py"),
        input_file_type="asyncapi",
        extra_args=[*ASYNCAPI_OPTIONS, *CLIENT, "--client-asyncapi-perspective", "client"],
        copy_files=[(SOURCE / "asyncapi-market-v3.yaml", tmp_path / "asyncapi.yaml")],
    )
    assert_output(
        (tmp_path / "client" / "protocols" / "_plans.py").read_text(encoding="utf-8"), name="plans", suffix=".py"
    )


@pytest.mark.cli_doc(
    options=["--client-tools"],
    option_description="""Add a tool table over the client's operations for agents (experimental).

`--client-tools functions` adds `tools.py` to the client package: `Toolset(client)` and `AsyncToolset(client)` hold a
tool for each operation, named by its client method with `_`, such as `pets_get_pet`. `search(query)` ranks the
tools by the words of their names, tags, routes, descriptions, and signatures; `schema(name)` gives the JSON schemas
of a tool's arguments and result, which Pydantic derives from the models; `call(name, arguments)` validates the JSON
arguments as JSON through the models, calls the client's method, and returns the JSON result, or an error value with
the failure's class, status, and bounded body, never its headers or URL; each credential the client placed on the
call's requests is replaced by `[redacted]` in both. The arguments are the operation's parameters by their Python
names and its JSON body as `body`, never a parameter at a credential's position or the request options, so the
credentials stay in the client. `read_only=True` leaves out the tools of methods that are not safe. An
operation whose arguments or success results are no JSON value, such as a binary upload or an event stream, keeps its
method and has no tool; generation warns why. Under `--untrusted-input` a tool's description leaves out the operation's
summary and description, and `schema(name)` leaves out the `description`, `title`, and `examples` of every JSON
schema, while the models keep theirs; a search or the catalog lists no tags. The models must be Pydantic v2 ones, and
AsyncAPI input refuses the option.

`--client-tools mcp` also adds `mcp_server.py`, which serves the same tools of the asyncio client over MCP through
the low-level server of the `mcp` SDK, whose release the printed requirements name. `server(client)` returns the
server, and `serve(make_client)` serves it on stdin and stdout with the client a function of yours builds, so the
credentials stay in your script; `python -m <package>.mcp_server --base-url URL` serves a client without credentials.
Each tool is listed with the JSON schemas `schema(name)` gives, without the output schema where it holds a pattern
Python's `re` rejects, which MCP clients cannot check, and with read-only and idempotent annotations from its HTTP
method, `read_only=True` or `--read-only` lists only the tools of safe methods, a refused argument or a failed call
is a result marked as an error, and an unknown tool name is a protocol error.""",
    input_schema="generation_platform/client/tools.yaml",
    cli_args=["--output", "models.py", *OPTIONS, *CLIENT, "--client-tools", "functions"],
    golden_output="api_generation/client_cli/tools.table.py",
)
def test_client_cli_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Add the tool table to a client package, leaving out the operations whose calls take or return no JSON value."""
    monkeypatch.chdir(tmp_path)
    with pytest.warns(UserWarning, match=r"Leaving \S+ \S+ \(client\.pets\.\w+\) out of the tools, since "):
        run_main_and_assert(
            input_path=Path("tools.yaml"),
            output_path=Path("models.py"),
            input_file_type="openapi",
            extra_args=[*OPTIONS, *CLIENT, "--client-tools", "functions"],
            copy_files=[(SOURCE / "tools.yaml", tmp_path / "tools.yaml")],
        )
    assert_output((tmp_path / "client" / "tools.py").read_text(encoding="utf-8"), name="table", suffix=".py")


def test_client_cli_tools_mcp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Add the MCP server module beside the tool table; the printed requirements gain the MCP SDK."""
    monkeypatch.chdir(tmp_path)
    with pytest.warns(UserWarning, match=r"Leaving \S+ \S+ \(client\.pets\.\w+\) out of the tools, since "):
        run_main_and_assert(
            input_path=Path("tools.yaml"),
            output_path=Path("models.py"),
            input_file_type="openapi",
            extra_args=[*OPTIONS, *CLIENT, "--client-tools", "mcp"],
            copy_files=[(SOURCE / "tools.yaml", tmp_path / "tools.yaml")],
        )
    assert_output(capsys.readouterr().err, name="notice")


@pytest.mark.parametrize(
    ("backend", "given"),
    [
        ("msgspec.Struct", ["--use-msgspec-tagged-unions", "--use-msgspec-nullable-enum-alias"]),
        ("pydantic_v2.dataclass", ["--use-missing-sentinel", "--target-pydantic-version", "2.14"]),
    ],
)
def test_client_cli_implied_settings(
    backend: str, given: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Set the backend settings the client needs and the run left unset, and say how to set them, after the run.

    The models are those of a model-only run given the same settings.
    """
    monkeypatch.chdir(tmp_path)
    _copy(tmp_path)
    source = ["--input", "options.yaml", "--input-file-type", "openapi", *OPTIONS, "--output-model-type", backend]
    run_main_with_args([*source, "--output", "models.py", *CLIENT])
    notice = capsys.readouterr().err
    run_main_with_args([*source, "--output", "given.py", *given])
    same = (tmp_path / "given.py").read_text(encoding="utf-8") == (tmp_path / "models.py").read_text(encoding="utf-8")
    assert_output(
        f"{notice}models equal those of a model-only run given {' '.join(given)}: {same}\n",
    )
