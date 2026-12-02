"""Generate the server and client targets through generate(): the options, the files, the errors, and the warnings."""

from __future__ import annotations

import json
import re
import shutil
import warnings
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from datamodel_code_generator import (
    ClientType,
    DataModelType,
    DocumentationAnnotationWarning,
    Error,
    GenerateConfig,
    InputFileType,
    OpenAPIScope,
    PythonVersion,
    ServerType,
    TargetPydanticVersion,
    generate,
    load_pyproject_config,
)
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.remote_lock import RemoteReferenceLock
from tests.capabilities import needs
from tests.conftest import (
    assert_directory_content,
    assert_generated_modules_output,
    assert_inputs_not_mutated,
    assert_output,
    write_generated_modules,
)
from tests.main.conftest import run_generate_and_assert, run_generate_file_and_assert, run_main_and_assert

DATA = Path(__file__).parents[1] / "data"
SERVER_SOURCE = DATA / "generation_platform" / "fastapi"
CLIENT_SOURCE = DATA / "generation_platform" / "client" / "cli"
MODELS: dict[str, Any] = {
    "input_file_type": InputFileType.OpenAPI,
    "target_python_version": PythonVersion.PY_311,
    "openapi_scopes": [OpenAPIScope.Schemas, OpenAPIScope.Api],
    "output_model_type": DataModelType.PydanticV2BaseModel,
    "formatters": [Formatter.BUILTIN],
    "disable_timestamp": True,
}
STRINGS: dict[str, Any] = {
    "input_file_type": "openapi",
    "target_python_version": "3.11",
    "openapi_scopes": ["schemas", "api"],
    "output_model_type": "pydantic_v2.BaseModel",
    "formatters": ["builtin"],
    "disable_timestamp": True,
}
SERVER: dict[str, Any] = {
    "generate_server": ServerType.FastAPI,
    "server_package": "server",
    "server_model_package": "models",
}
CLIENT: dict[str, Any] = {
    "generate_client": ClientType.HTTPX2,
    "client_package": "client",
    "client_model_package": "models",
}


def _server(root: Path, source: str = "pets.yaml") -> Path:
    shutil.copy2(SERVER_SOURCE / source, root / source)
    return Path(source)


def _client(root: Path) -> Path:
    for name in ("options.yaml", "protocols.json"):
        shutil.copy2(CLIENT_SOURCE / name, root / name)
    return Path("options.yaml")


def _split(modules: dict[tuple[str, ...], str]) -> tuple[dict[tuple[str, ...], str], dict[tuple[str, ...], str]]:
    """Separate the Python modules of a result from its other files."""
    python = {path: text for path, text in modules.items() if path[-1].endswith(".py")}
    return python, {path: text for path, text in modules.items() if path not in python}


def _compare_written(modules: Any, root: Path) -> None:
    """Compare every returned file with the file a write run left at the same path under root.

    The write run also writes the stubs of the user's `services` modules, which a run without an output never returns.
    """
    for services in [path for path in root.rglob("services") if path.is_dir()]:
        shutil.rmtree(services)
    python, other = _split(modules)
    copied = {path: text for path, text in python.items() if path[:2] == ("client", "_runtime")}
    kept = {path: text for path, text in python.items() if path not in copied}
    if copied:
        write_generated_modules(returned := root.with_name(f"{root.name}-returned"), copied)
        assert_directory_content(root / "client" / "_runtime", against=returned / "client" / "_runtime")
    assert_generated_modules_output(kept, name="python")
    written = [path.relative_to(root).parts for path in root.rglob("*.py")]
    assert_generated_modules_output(
        {
            parts: root.joinpath(*parts).read_text(encoding="utf-8")
            for parts in written
            if parts[:2] != ("client", "_runtime")
        },
        name="python",
    )
    assert_generated_modules_output(other, pattern="*", name="files")
    assert_generated_modules_output(
        {path: root.joinpath(*path).read_text(encoding="utf-8") for path in other}, pattern="*", name="files"
    )


@pytest.mark.parametrize("form", ["enums", "strings", "config", "loaded"])
def test_generate_server(form: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the models and the server package the command line writes, from keywords, a config, or pyproject.toml.

    Enum members and their values give the same package.
    """
    monkeypatch.chdir(tmp_path)
    source = _server(tmp_path)
    match form:
        case "enums":
            generate(source, **MODELS, **SERVER, output=Path("models.py"), server_output=Path("server"))
        case "strings":
            generate(
                source,
                **STRINGS,
                output="models.py",
                generate_server="fastapi",
                server_output="server",
                server_package="server",
                server_model_package="models",
            )
        case "config":
            generate(source, config=GenerateConfig(**MODELS, **SERVER, output="models.py", server_output="server"))
        case _:
            (tmp_path / "pyproject.toml").write_text(
                '[tool.datamodel-codegen]\noutput = "models.py"\ngenerate-server = "fastapi"\n'
                'server-output = "server"\nserver-package = "server"\nserver-model-package = "models"\n'
                "server-router-names = '{}'\n",
                encoding="utf-8",
            )
            (elsewhere := tmp_path / "elsewhere").mkdir()
            monkeypatch.chdir(elsewhere)
            generate(tmp_path / source, config=load_pyproject_config(tmp_path, overrides=MODELS))
    assert_output((tmp_path / "models.py").read_text(encoding="utf-8"), suffix=".py")
    assert_directory_content(tmp_path / "server")


def test_generate_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the models and the client package the command line writes."""
    monkeypatch.chdir(tmp_path)
    generate(_client(tmp_path), **MODELS, **CLIENT, output=Path("models.py"), client_output=Path("client"))
    assert_output((tmp_path / "models.py").read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output(
        (tmp_path / "client" / "resources" / "pets" / "_sync.py").read_text(encoding="utf-8"),
        name="client",
        suffix=".py",
    )


@pytest.mark.parametrize("form", ["options", "loaded-overrides", "loaded-pyproject", "command-line"])
def test_generate_client_reads_additional_imports_of_extra_template_data(
    form: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Import what the extra template data declares in the models of a client run, on every path alike.

    The custom client templates get the rest of the `#all#` data without the imports, as the model templates do.
    """
    monkeypatch.chdir(tmp_path)
    source = _client(tmp_path)
    (templates := tmp_path / "templates" / "client").mkdir(parents=True)
    (templates / "readme.jinja2").write_text(
        "additional_imports: {{ additional_imports | default('none') }}, note: {{ note }}\n", encoding="utf-8"
    )
    extra_template_data = {"#all#": {"additional_imports": ["typing.final"], "note": "kept"}}
    (tmp_path / "data.json").write_text(json.dumps(extra_template_data), encoding="utf-8")
    options: dict[str, Any] = {
        **MODELS,
        **CLIENT,
        "output": Path("models.py"),
        "client_output": Path("client"),
        "custom_template_dir": Path("templates"),
    }
    match form:
        case "options":
            with assert_inputs_not_mutated({"extra_template_data": extra_template_data}):
                generate(source, **options, extra_template_data=extra_template_data)
        case "loaded-overrides":
            (tmp_path / "pyproject.toml").write_text('[tool.datamodel-codegen]\nclient-output = "client"\n')
            overrides = {**options, "extra_template_data": extra_template_data}
            generate(source, config=load_pyproject_config(tmp_path, overrides=overrides))
        case "loaded-pyproject":
            (tmp_path / "pyproject.toml").write_text('[tool.datamodel-codegen]\nextra-template-data = "data.json"\n')
            generate(source, config=load_pyproject_config(tmp_path, overrides=options))
        case _:
            run_main_and_assert(
                input_path=source,
                output_path=Path("models.py"),
                input_file_type="openapi",
                extra_args=[
                    *("--target-python-version", "3.11", "--openapi-scopes", "schemas", "api"),
                    *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin"),
                    *("--generate-client", "httpx2", "--client-package", "client", "--client-model-package", "models"),
                    *("--client-output", "client", "--custom-template-dir", "templates"),
                    *("--extra-template-data", "data.json", "--disable-timestamp"),
                ],
                name="model",
            )
    assert_output((tmp_path / "models.py").read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output((tmp_path / "client" / "README.md").read_text(encoding="utf-8"), name="readme")


def test_generate_server_options_without_selector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Server options without --generate-server have no effect: the models are those of a model-only run."""
    monkeypatch.chdir(tmp_path)
    run_generate_file_and_assert(
        input_path=_server(tmp_path),
        output_path=tmp_path / "models.py",
        **MODELS,
        server_output=Path("server"),
        server_layout="single",
        server_primary_responses={"/paths/~1pets/get": {"status_code": 999}},
        client_signature_style="unpack",
    )
    assert_output(f"server written: {(tmp_path / 'server').exists()}\n")


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (
            {"generate_server": "fastapi", "server_output": None},
            "--generate-server requires --server-output, --server-package and --server-model-package",
        ),
        (
            {"generate_server": "fastapi", "server_package": "server", "output": None},
            "--generate-server requires --server-model-package",
        ),
        (
            {"generate_client": "httpx2", "output": None},
            "--generate-client requires --client-package and --client-model-package",
        ),
        ({**SERVER, **CLIENT}, "--generate-server and --generate-client cannot be used together"),
        ({**SERVER, "input_file_type": "auto"}, "--generate-server requires --input-file-type openapi, not auto"),
        (
            {**CLIENT, "input_file_type": InputFileType.JsonSchema},
            "--generate-client requires --input-file-type openapi or asyncapi, not jsonschema",
        ),
        ({**SERVER, "openapi_scopes": ["schemas"]}, "--generate-server requires --openapi-scopes to include api"),
        (
            {**SERVER, "output_model_type": "msgspec.Struct"},
            (
                "--output-model-type: The fastapi target does not support 'msgspec.Struct'; "
                "use 'pydantic_v2.BaseModel' or 'pydantic_v2.dataclass'"
            ),
        ),
        (
            {**SERVER, "target_python_version": "3.10"},
            "--target-python-version: The fastapi target needs a target Python version of 3.11 or later",
        ),
        (
            {**SERVER, "target_pydantic_version": "2.12"},
            (
                "--target-pydantic-version: The fastapi target needs a target pydantic version of 2.14 or later; "
                "leave it unset or use '2.14'"
            ),
        ),
        (
            {**CLIENT, "target_pydantic_version": TargetPydanticVersion.V2},
            (
                "--target-pydantic-version: The client target needs a target pydantic version of 2.14 or later; "
                "leave it unset or use '2.14'"
            ),
        ),
        (
            {**CLIENT, "output_model_type": "pydantic_v2.dataclass", "use_missing_sentinel": False},
            (
                "The client target needs --use-missing-sentinel with --target-pydantic-version 2.14 for "
                "'pydantic_v2.dataclass' models, whose fields cannot tell an unset member from None"
            ),
        ),
        (
            {**SERVER, "use_missing_sentinel": True, "target_pydantic_version": "2.11"},
            (
                "The fastapi target needs --target-pydantic-version 2.14 for --use-missing-sentinel, so that the "
                "models import MISSING from pydantic"
            ),
        ),
        (
            {
                **CLIENT,
                "use_missing_sentinel": True,
                "output_model_type": "pydantic_v2.dataclass",
                "target_pydantic_version": "2.12",
            },
            (
                "The client target needs --target-pydantic-version 2.14 for --use-missing-sentinel, so that the "
                "models import MISSING from pydantic"
            ),
        ),
        (
            {**CLIENT, "output_model_type": "pydantic_v2.dataclass", "target_pydantic_version": "2.11"},
            (
                "The client target needs --target-pydantic-version 2.14 for --use-missing-sentinel, which it sets for "
                "'pydantic_v2.dataclass' models, so that the models import MISSING from pydantic"
            ),
        ),
        (
            {
                **CLIENT,
                "output_model_type": "msgspec.Struct",
                "use_msgspec_tagged_unions": False,
                "use_msgspec_nullable_enum_alias": False,
            },
            (
                "The client target needs --use-msgspec-tagged-unions for 'msgspec.Struct' models, so that their "
                "discriminated unions can be decoded; The client target needs --use-msgspec-nullable-enum-alias for "
                "'msgspec.Struct' models, so that their enums that list null can be decoded"
            ),
        ),
        (
            {
                **CLIENT,
                "output_model_type": "msgspec.Struct",
                "use_msgspec_tagged_unions": True,
                "use_msgspec_nullable_enum_alias": False,
            },
            (
                "The client target needs --use-msgspec-nullable-enum-alias for 'msgspec.Struct' models, so that their "
                "enums that list null can be decoded"
            ),
        ),
        (
            {**SERVER, "server_primary_responses": {"/paths/~1pets/post": {"status_code": 700}}},
            (
                "Invalid --server-primary-responses: /paths/~1pets/post.status_code: "
                "Input should be less than or equal to 599"
            ),
        ),
        (
            {**SERVER, "server_package": "server-package"},
            "--server-package must be a dotted Python import path",
        ),
        (
            {**CLIENT, "client_operations": {"/paths/~1pets/get": {"parameter_names": {"query:limit": "1st"}}}},
            (
                "--client-operations['/paths/~1pets/get'].parameter_names['query:limit']: "
                "A parameter name needs a location, a wire name, and an identifier"
            ),
        ),
        (
            {**SERVER, "encoding": "nosuch"},
            "Unable to encode output using encoding 'nosuch': unknown encoding: nosuch",
        ),
        (
            {**CLIENT, "encoding": "hex"},
            (
                "Unable to encode output using encoding 'hex': 'hex' is not a text encoding; "
                "use codecs.encode() to handle arbitrary codecs"
            ),
        ),
    ],
    ids=[
        "requires-output",
        "requires-package",
        "client-requires-package",
        "both",
        "input-file-type",
        "client-input-file-type",
        "api-scope",
        "backend",
        "target-python",
        "target-pydantic",
        "client-target-pydantic",
        "client-dataclass-sentinel",
        "sentinel-target-2.11",
        "client-dataclass-sentinel-target",
        "client-dataclass-implied-sentinel-target",
        "client-msgspec-options",
        "client-msgspec-nullable-enum-alias",
        "json-value",
        "package",
        "keyed",
        "unknown-encoding",
        "client-not-text-encoding",
    ],
)
def test_generate_target_errors(options: dict[str, Any], message: str, tmp_path: Path) -> None:
    """Refuse a target the options cannot generate with the message the command line prints, writing nothing."""
    run_generate_and_assert(
        input_=SERVER_SOURCE / "pets.yaml",
        expected_error=Error,
        expected_error_match=f"^{re.escape(message)}$",
        **{
            **MODELS,
            "output": tmp_path / "models.py",
            "server_output": tmp_path / "server",
            "client_output": tmp_path / "client",
            **options,
        },
    )
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")


def test_generate_server_lock_overlap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse a lock update inside the server output, as a lock inside the model output is refused.

    A write run also refuses a lock update that another caller resolved, since it could not publish that update.
    """
    monkeypatch.chdir(tmp_path)
    source, server = _server(tmp_path), tmp_path / "server"
    run_generate_and_assert(
        input_=source,
        expected_error=Error,
        expected_error_match=f"^{re.escape(f'Server output and Remote lock paths must not overlap: {server}')}$",
        **MODELS,
        **SERVER,
        output=Path("models.py"),
        server_output=Path("server"),
        update_lock=True,
        lockfile=Path("server", "api.lock"),
    )
    config = GenerateConfig(**MODELS, **SERVER, output=Path("models.py"), server_output=Path("server"))
    config.resolve_remote_lock(RemoteReferenceLock.open(tmp_path / "api.lock", update=True, locked=False))
    run_generate_and_assert(
        input_=source,
        expected_error=Error,
        expected_error_match=(
            f"^{re.escape('--update-lock: A target run cannot publish a remote lock update that another caller owns')}$"
        ),
        config=config,
    )
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")


@pytest.mark.parametrize(
    ("model_package", "output", "message"),
    [
        (
            "server.application",
            "server/application.py",
            "server/application.py: Two generated files resolve to the same path",
        ),
        ("server", "server.py", "server.py: The module has the name of a generated package directory beside it"),
        (
            "server.routers",
            "server/routers.py",
            "server/routers.py: The module has the name of a generated package directory beside it",
        ),
    ],
    ids=["same-path", "package-name", "subpackage-name"],
)
@pytest.mark.parametrize("written", [False, True])
def test_generate_server_collisions(
    model_package: str, output: str, message: str, written: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse models that collide with the package, naming them alike whether the run writes the files or not."""
    monkeypatch.chdir(tmp_path)
    run_generate_and_assert(
        input_=_server(tmp_path),
        expected_error=Error,
        expected_error_match=f"^{re.escape(message)}$",
        **MODELS,
        **{**SERVER, "server_model_package": model_package},
        **({"output": Path(output), "server_output": Path("server")} if written else {}),
    )
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")


@pytest.mark.parametrize("output", ["models.py", None])
def test_generate_server_unencodable_text(output: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse a package file the encoding cannot write, with or without an output, writing nothing."""
    monkeypatch.chdir(tmp_path)
    run_generate_and_assert(
        input_=DATA / "generation_platform" / "targets" / "spec" / "encoding.yaml",
        expected_error=Error,
        expected_error_match=(
            r"^Unable to encode output using encoding 'latin-1': 'latin-1' codec can't encode character '\\u6f22' "
            r"in position \d+: ordinal not in range\(256\)$"
        ),
        **MODELS,
        **SERVER,
        output=output,
        server_output=Path("server"),
        encoding="latin-1",
    )
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")


def test_generate_target_input_errors(tmp_path: Path) -> None:
    """Refuse a list of inputs and an unknown choice like the model options."""
    run_generate_and_assert(
        input_=[SERVER_SOURCE / "pets.yaml"],
        expected_error=Error,
        expected_error_match=f"^{re.escape('input: Target generation reads one root document, not a list')}$",
        **MODELS,
        **SERVER,
        output=tmp_path / "models.py",
        server_output=tmp_path / "server",
    )
    run_generate_and_assert(
        input_=SERVER_SOURCE / "pets.yaml",
        expected_error=ValidationError,
        expected_error_match="generate_server\n  Input should be 'fastapi'",
        **MODELS,
        generate_server="flask",
    )


@pytest.mark.parametrize("target", [SERVER, CLIENT], ids=["server", "client"])
@pytest.mark.parametrize(
    ("fixture_name", "message"),
    [
        pytest.param(
            "integer_media_type_reference.yaml",
            "Error at schema path 'integer_media_type_reference.yaml#/paths/~1pets/post/requestBody/content/1': "
            "media type 1 is not a string",
            id="media-type-of-reference",
        ),
        pytest.param(
            "integer_encoding_property_name_without_headers.yaml",
            "Error at schema path 'integer_encoding_property_name_without_headers.yaml"
            "#/paths/~1pets/post/requestBody/content/multipart~1form-data/encoding/1': "
            "encoding property name 1 is not a string",
            id="encoding-property-name",
        ),
        pytest.param(
            "integer_form_encoding_header_name.yaml",
            "Error at schema path 'integer_form_encoding_header_name.yaml"
            "#/paths/~1pets/post/requestBody/content/application~1x-www-form-urlencoded/encoding/name/headers/1': "
            "header name 1 is not a string",
            id="form-encoding-header-name",
        ),
        pytest.param(
            "integer_link_name.yaml",
            "Error at schema path 'integer_link_name.yaml#/paths/~1pets/get/responses/200/links/1': "
            "link name 1 is not a string",
            id="link-name",
        ),
        pytest.param(
            "integer_security_scheme_name.yaml",
            "Error at schema path 'integer_security_scheme_name.yaml#/components/securitySchemes/1': "
            "component name 1 is not a string",
            id="security-scheme-name",
        ),
        pytest.param(
            "integer_and_string_status.yaml",
            "Error at schema path 'integer_and_string_status.yaml#/paths/~1pets/get/responses/200': "
            "response status 200 is given by two keys, 200 and '200'",
            id="integer-and-string-status",
        ),
        pytest.param(
            "range_and_lowercase_range_status.yaml",
            "Error at schema path 'range_and_lowercase_range_status.yaml#/paths/~1pets/get/responses/2xx': "
            "response status 2XX is given by two keys, '2XX' and '2xx'",
            id="range-and-lowercase-range-status",
        ),
    ],
)
def test_generate_target_key_errors(fixture_name: str, message: str, target: dict[str, Any], tmp_path: Path) -> None:
    """Refuse a key that is no string or repeats a response status where the target locates by it, writing nothing."""
    run_generate_and_assert(
        input_=DATA / "malformed" / fixture_name,
        expected_error=Error,
        expected_error_match=f"^{re.escape(message)}$",
        **{
            **MODELS,
            "output": tmp_path / "models.py",
            "server_output": tmp_path / "server",
            "client_output": tmp_path / "client",
            **target,
        },
    )
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")


@pytest.mark.parametrize("output", ["models.py", None])
def test_generate_server_warnings(output: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Warn once about documentation the served document leaves out, from the package, with or without an output."""
    monkeypatch.chdir(tmp_path)
    source = _server(tmp_path, "callbacks.yaml")
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("ignore")
        warnings.filterwarnings("default", category=DocumentationAnnotationWarning, module="datamodel_code_generator")
        for _ in range(2):
            generate(source, **MODELS, **SERVER, output=output, server_output=Path("server"))
    assert_output(
        "".join(
            f"{item.category.__name__}: {item.message}\n"
            for item in recorded
            if issubclass(item.category, DocumentationAnnotationWarning)
        ),
    )


def test_generate_reads_a_leading_tilde_of_an_output_as_the_home_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write the models, the model metadata and the package under the home directory a leading `~` names.

    The checks of the remote lock read the paths there too, as the command line does: a lock inside `~/client` is
    refused, and the lock `./~/client/api.lock` lies apart from the package.
    """
    (home := tmp_path / "home").mkdir()
    (work := tmp_path / "work").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(work)
    source, package = _client(work), home / "client"
    run_generate_and_assert(
        input_=source,
        expected_error=Error,
        expected_error_match=f"^{re.escape(f'Client output and Remote lock paths must not overlap: {package}')}$",
        **MODELS,
        **CLIENT,
        output=Path("models.py"),
        client_output=Path("~/client"),
        update_lock=True,
        lockfile=Path("~/client/api.lock"),
    )
    generate(
        source,
        **MODELS,
        **CLIENT,
        output=Path("~/models.py"),
        emit_model_metadata=Path("~/metadata.json"),
        client_output=Path("~/client"),
        update_lock=True,
        lockfile=work / "~" / "client" / "api.lock",
    )
    written = sorted(
        path.relative_to(tmp_path).as_posix()
        for path in tmp_path.rglob("*")
        if path.is_file() and not path.is_relative_to(package)
    )
    assert_output(f"package: {(package / '__init__.py').is_file()}\nwritten: {written}\n")


@needs("posix")
@pytest.mark.parametrize(
    ("field", "option", "options"),
    [
        pytest.param("output", "--output", MODELS, id="output"),
        pytest.param("emit_model_metadata", "--emit-model-metadata", MODELS, id="emit_model_metadata"),
        pytest.param("client_output", "--client-output", {**MODELS, **CLIENT}, id="client_output"),
        pytest.param("server_output", "--server-output", {**MODELS, **SERVER}, id="server_output"),
    ],
)
def test_generate_output_path_of_an_unknown_user_is_a_configuration_error(
    field: str, option: str, options: dict[str, Any]
) -> None:
    """A ``~user`` that names no user in a path the run writes ends in the command line's error, not a RuntimeError."""
    run_generate_and_assert(
        input_=CLIENT_SOURCE / "options.yaml",
        expected_error=Error,
        expected_error_match=re.escape(
            f"Invalid path for {option}: ~nouser_xyz/x: the user after '~' has no home directory"
        ),
        **options,
        **{field: Path("~nouser_xyz/x")},
    )


@pytest.mark.parametrize("output", ["models.py", None])
def test_generate_server_lock(output: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Publish a lock update with the files of a write run, and alone without an output."""
    monkeypatch.chdir(tmp_path)
    generate(_server(tmp_path), **MODELS, **SERVER, output=output, server_output=Path("server"), update_lock=True)
    assert_output(
        (tmp_path / "datamodel-codegen.lock").read_text(encoding="utf-8"),
    )
    assert_output(
        f"written: {sorted(path.name for path in tmp_path.iterdir())}\n",
        name="written",
    )


def test_generate_server_without_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Return every model and server file under its import path, as the write run writes them, and write nothing."""
    monkeypatch.chdir(tmp_path)
    modules = generate(_server(tmp_path), **MODELS, **SERVER)
    assert_output(f"written: {sorted(path.name for path in tmp_path.iterdir())}\n")
    python, _ = _split(modules)
    assert_generated_modules_output(python, name="python")
    generate(Path("pets.yaml"), **MODELS, **SERVER, output=Path("models.py"), server_output=Path("server"))
    _compare_written(modules, tmp_path)


@pytest.mark.parametrize(
    ("source", "options", "written"),
    [
        (
            "pets.yaml",
            {"server_package": "pkg.server", "server_model_package": "pkg.models"},
            {"output": Path("pkg", "models.py"), "server_output": Path("pkg", "server")},
        ),
        (
            "pets.yaml",
            {"server_package": "server", "server_model_package": "server.models"},
            {"output": Path("server", "models.py"), "server_output": Path("server")},
        ),
    ],
    ids=["dotted", "models-inside"],
)
def test_generate_server_without_output_layouts(
    source: str, options: dict[str, Any], written: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Place dotted packages and models inside the package where their import paths put them."""
    (root := tmp_path / "root").mkdir()
    monkeypatch.chdir(root)
    modules = generate(_server(root, source), **MODELS, **{**SERVER, **options})
    (write := tmp_path / "write").mkdir()
    monkeypatch.chdir(write)
    generate(_server(write, source), **MODELS, **{**SERVER, **options}, **written)
    _compare_written(modules, write)


def test_generate_server_without_output_modular(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Return modular models as the package their import path names, with the side files a model run writes."""
    shutil.copytree(DATA / "generation_platform" / "targets" / "spec", tmp_path / "spec")
    (root := tmp_path / "root").mkdir()
    monkeypatch.chdir(root)
    side = {"emit_model_metadata": Path("metadata.json")}
    modules = generate(tmp_path / "spec" / "modular.yaml", **MODELS, **SERVER, **side)
    assert_output(f"written: {sorted(path.name for path in root.iterdir())}\n")
    (write := tmp_path / "write").mkdir()
    monkeypatch.chdir(write)
    generate(
        tmp_path / "spec" / "modular.yaml",
        **MODELS,
        **SERVER,
        **side,
        output=Path("models"),
        server_output=Path("server"),
    )
    _compare_written(modules, write)
    assert_output((root / "metadata.json").read_text(encoding="utf-8"), name="metadata", suffix=".json")
    assert_output((write / "metadata.json").read_text(encoding="utf-8"), name="metadata", suffix=".json")


@pytest.mark.parametrize("form", ["keywords", "loaded", "settings-path"])
def test_generate_server_without_output_settings(form: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Format with the settings found from the working directory, as a write run into it does.

    Loading pyproject.toml with the output overridden to None returns the files of its write run, and a relative
    settings path names a directory under the working directory.
    """
    monkeypatch.chdir(tmp_path)
    (settings := tmp_path / ("settings" if form == "settings-path" else "")).mkdir(exist_ok=True)
    (settings / "pyproject.toml").write_text(
        '[tool.ruff]\nline-length = 60\n\n[tool.datamodel-codegen]\noutput = "models.py"\ngenerate-server = "fastapi"\n'
        'server-output = "server"\nserver-package = "server"\nserver-model-package = "models"\n',
        encoding="utf-8",
    )
    source = _server(tmp_path)
    options = {**MODELS, **SERVER, **({"settings_path": Path("settings")} if form == "settings-path" else {})}
    if form == "loaded":
        modules = generate(source, config=load_pyproject_config(overrides={**MODELS, "output": None}))
    else:
        modules = generate(source, **options)
    generate(source, **options, output=Path("models.py"), server_output=Path("server"))
    _compare_written(modules, tmp_path)
    assert_output(modules["server", "application.py"], suffix=".py")


def test_generate_client_without_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Return every model and client file as the write run writes them."""
    (root := tmp_path / "root").mkdir()
    monkeypatch.chdir(root)
    modules = generate(_client(root), **MODELS, **CLIENT)
    (write := tmp_path / "write").mkdir()
    monkeypatch.chdir(write)
    generate(_client(write), **MODELS, **CLIENT, output=Path("models.py"), client_output=Path("client"))
    _compare_written(modules, write)


@pytest.mark.parametrize(
    ("backend", "given"),
    [
        (DataModelType.PydanticV2BaseModel, {}),
        (
            DataModelType.PydanticV2Dataclass,
            {"use_missing_sentinel": True, "target_pydantic_version": TargetPydanticVersion.V2_14},
        ),
    ],
    ids=["basemodel", "dataclass"],
)
def test_generate_server_implied_settings(
    backend: DataModelType,
    given: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Set the model settings the server needs that the arguments leave unset, silently, as generate() runs."""
    monkeypatch.chdir(tmp_path)
    source = _server(tmp_path)
    unset = {key: value for key, value in MODELS.items() if key not in {"openapi_scopes", "target_python_version"}}
    generate(
        source,
        **{**unset, "output_model_type": backend},
        **SERVER,
        output=Path("models.py"),
        server_output=Path("server"),
    )
    printed = capsys.readouterr()
    explicit = {**MODELS, "output_model_type": backend, **given}
    generate(source, **explicit, output=Path("given.py"))
    same = (tmp_path / "given.py").read_text(encoding="utf-8") == (tmp_path / "models.py").read_text(encoding="utf-8")
    assert_output(
        f"printed {printed.out + printed.err!r}; models equal those of a model-only run given the settings: {same}\n",
    )
