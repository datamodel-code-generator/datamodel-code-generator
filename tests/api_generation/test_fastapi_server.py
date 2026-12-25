"""Serve generated FastAPI packages over HTTP: parameters, bodies, forms, results, responses, and handler checks.

The cross-target cases call each server through the client generated from the same document.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.capabilities import needs

pytest.importorskip("fastapi")  # ruff: ignore[banned-api]

from fastapi.testclient import TestClient

from scripts.build_docs_examples import (
    CLIENT_HOWTO,
    CLIENT_HOWTO_SCRIPTS,
    DOCS_PROJECTS,
    TUTORIAL,
    api_quick_start_arguments,
    docs_project_arguments,
)
from tests.api_generation.support.cross_targets import Recorder, cross_report, service
from tests.api_generation.support.docs_tutorial import generate_project, run_python, run_tests, serve
from tests.api_generation.support.fastapi_charsets import text_charsets
from tests.api_generation.support.fastapi_entrypoint import (
    fastapi_dependencies_report,
    fastapi_entrypoint_report,
    readme_examples_report,
    run_commands_report,
)
from tests.api_generation.support.fastapi_openapi import SCENARIOS, fastapi_openapi_report
from tests.api_generation.support.fastapi_server import fastapi_server_report
from tests.api_generation.support.fastapi_upstream import fastapi_upstream_report
from tests.api_generation.support.generated_packages import generated_root, import_generated
from tests.api_generation.support.model_codec_builtin import builtin_codec_report, builtin_codec_startup_report
from tests.conftest import (
    assert_generated_modules_output,
    assert_output,
)
from tests.main.conftest import run_main_with_args

DATA = Path(__file__).parents[1] / "data"
CODECS = DATA / "generation_platform/codecs/pydantic"
PRESET = needs("type-statements")
PUBLIC_MISSING = needs("public-missing-sentinel")


@pytest.mark.parametrize(
    "case",
    [
        "pets",
        "pets-type-checking",
        "pets-type-checking-default",
        "pets-type-checking-off",
        "unbound",
        "parameters",
        pytest.param("strict", marks=PUBLIC_MISSING),
        pytest.param("strict-annotated", marks=PUBLIC_MISSING),
        pytest.param("strict-preset", marks=PRESET),
        "defaults",
        "defaults-annotated",
        pytest.param("defaults-preset", marks=PRESET),
        "kinds",
        "kinds-annotated",
        "kinds-decimal",
        "kinds-literal",
        "patterns",
        "patterns-annotated",
        "errors",
        "bodies",
        pytest.param("nullable", marks=PUBLIC_MISSING),
        pytest.param("nullable-3-0", marks=PUBLIC_MISSING),
        pytest.param("nullable-3-0-strict", marks=PUBLIC_MISSING),
        "nullable-alias",
        pytest.param("nullable-force-optional", marks=PUBLIC_MISSING),
        pytest.param("nullable-parameters", marks=PUBLIC_MISSING),
        "nullable-parameters-31",
        pytest.param("mapping-annotations", marks=PUBLIC_MISSING),
        "results",
        "required-defaults",
        "required-defaults-literal",
        "required-defaults-templates",
        "nullable-results",
        pytest.param("nullable-results-3-0", marks=PUBLIC_MISSING),
        "nullable-results-alias",
        "security",
        "security-templates",
        "unaccepted",
        "customized",
        "locals",
        "naming",
        "naming-snake",
        "naming-parent-prefixed",
        "naming-full-path",
        "naming-primary-first",
        "unauthorized",
        pytest.param("variants", marks=PUBLIC_MISSING),
        pytest.param("variants-request-response", marks=PUBLIC_MISSING),
        pytest.param("variants-modular", marks=PUBLIC_MISSING),
        pytest.param("variants-reuse", marks=PUBLIC_MISSING),
        pytest.param("forms", marks=PUBLIC_MISSING),
        pytest.param("forms-by-name", marks=PUBLIC_MISSING),
        pytest.param("forms-by-alias", marks=PUBLIC_MISSING),
        pytest.param("held-extras", marks=PUBLIC_MISSING),
        pytest.param("held-extras-ignore", marks=PUBLIC_MISSING),
        pytest.param("held-extras-forbid", marks=PUBLIC_MISSING),
        pytest.param("held-extras-allow", marks=PUBLIC_MISSING),
        "held-extras-base",
        pytest.param("held-extras-base-dataclass", marks=PUBLIC_MISSING),
        "held-bases",
        pytest.param("responses", marks=PUBLIC_MISSING),
        "nested-models",
        "stale",
        "spellings",
        "spellings-exact",
    ],
)
def test_fastapi_server(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Generate each server, then build its router from handwritten services and exchange requests with it.

    The snapshotted packages pin their Python modules and the served OpenAPI document.
    """
    report, packages, documents = fastapi_server_report(case, tmp_path, monkeypatch)
    assert_output(report, name="report")
    package = {(backend, *parts): body for backend, modules in packages.items() for parts, body in modules.items()}
    assert_generated_modules_output({**package, **documents}, pattern="*", name="package")


@pytest.mark.parametrize(
    "case",
    [
        "pets",
        "parameters",
        "styles",
        "headers",
        "security",
        "bodies",
        "variants",
        "results",
        "nullable",
        pytest.param("merged_nullable", marks=PUBLIC_MISSING),
        "pagination",
        "streams",
        "ndjson",
        pytest.param("raw", marks=PUBLIC_MISSING),
        pytest.param("raw_strict", marks=PUBLIC_MISSING),
        "content_media_type",
        "content_media_type_bytes",
        pytest.param("extras", marks=PUBLIC_MISSING),
        pytest.param("reused_forms", marks=PUBLIC_MISSING),
        "forms",
        "forms_30",
        "forms_read_only",
        "bound_texts",
        "bound_texts_reuse",
        "bound_parts",
        "bound_parts_variants",
        "tag_forms",
        "required",
        "upper_alike",
        "overridden_containers",
        "mapping_annotations",
        "ref_siblings",
        "ref_siblings_30",
        "ref_siblings_30_ignored",
        "binary_json",
        "union_parts",
        "tools",
    ],
)
def test_generated_client(case: str, tmp_path: Path) -> None:
    assert_output(cross_report(case, tmp_path))


@pytest.mark.parametrize("case", list(SCENARIOS))
def test_fastapi_openapi(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_output(fastapi_openapi_report(case, tmp_path, monkeypatch))


def test_fastapi_upstream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_output(fastapi_upstream_report(tmp_path, monkeypatch))


def test_text_charsets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_output(text_charsets(tmp_path, monkeypatch))


@pytest.mark.parametrize(
    ("source", "cases"),
    [
        ("pets", "pets-basemodel"),
        pytest.param("pets", "pets-dataclass", marks=PUBLIC_MISSING),
        ("pets", "pets-aliases"),
        ("pets", "pets-noalias"),
        ("pets", "pets-noalias-forbid"),
        ("pets", "pets-generator"),
        ("pets", "pets-serialization"),
        pytest.param("pets", "pets-missing", marks=PUBLIC_MISSING),
        ("pets", "pets-strict"),
        ("pets", "pets-forbid"),
        ("pets", "pets-allow"),
        ("pets", "pets-custom"),
        ("pets", "pets-variants"),
        ("pets", "pets-schemas-scope"),
        ("pets", "pets-paths-scope"),
        ("shapes", "shapes-basemodel"),
        pytest.param("shapes", "shapes-dataclass", marks=PUBLIC_MISSING),
        ("shapes", "shapes-variants"),
        ("shapes", "shapes-annotated"),
        ("shapes", "shapes-choices"),
        ("loose", "loose-basemodel"),
        ("collisions", "collisions"),
        ("extras", "extras-basemodel"),
        ("extras", "extras-dataclass"),
        ("zoo", "zoo-collapsed"),
        ("choice", "choice"),
        ("ids", "ids"),
        ("containers", "containers-noalias"),
        ("types", "types-constrained"),
        ("types", "types-annotated"),
        ("legacy", "legacy"),
    ],
)
def test_pydantic_codecs(source: str, cases: str, tmp_path: Path) -> None:
    assert_output(builtin_codec_report(CODECS / f"{source}.yaml", CODECS / f"{cases}.json", tmp_path, server=True))


@pytest.mark.abnormal_path("generated models or bindings edited out of sync after generation")
@pytest.mark.parametrize(
    "cases",
    ["pets-startup", pytest.param("pets-startup-dataclass", marks=PUBLIC_MISSING), "pets-startup-noalias"],
)
def test_pydantic_codec_startup(cases: str, tmp_path: Path) -> None:
    assert_output(builtin_codec_startup_report(CODECS / "pets.yaml", CODECS / f"{cases}.json", tmp_path, server=True))


@PRESET
@pytest.mark.parametrize("project", ["tutorial", "howto"])
def test_docs_project(
    project: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    generated = generate_project(
        DOCS_PROJECTS / project, tmp_path / project, docs_project_arguments(project), monkeypatch, capsys
    )
    assert_output(generated.notice, name="notice")
    assert_output(generated.files, name="files")
    for path, role in (("app/models.py", "models"), ("app/server/services.py", "services")):
        assert_output((generated.root / path).read_text(encoding="utf-8"), name=role, suffix=".py")
    assert_output(run_tests(generated.root, "test_app.py"), name="pytest")


@PRESET
def test_docs_tutorial_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    server = generate_project(TUTORIAL, tmp_path / "server", docs_project_arguments("tutorial"), monkeypatch, capsys)
    with serve(server.root, "app.server.main:app") as url:
        client = generate_project(
            TUTORIAL, tmp_path / "client", api_quick_start_arguments("client"), monkeypatch, capsys, server_url=url
        )
        assert_output(client.notice, name="notice")
        assert_output(client.files, name="files")
        sync = client.root / "app/client/resources/pets/_sync.py"
        assert_output(sync.read_text(encoding="utf-8"), name="sync", suffix=".py")
        for script, role in (("call.py", "call"), ("call_async.py", "call_async")):
            assert_output(run_python(client.root, script), name=role)


@PRESET
def test_docs_client_howto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    project = generate_project(
        CLIENT_HOWTO, tmp_path / "client-howto", docs_project_arguments("client-howto"), monkeypatch, capsys
    )
    assert_output(project.notice, name="notice")
    for script, role in zip(
        (*CLIENT_HOWTO_SCRIPTS, "generate"),
        (
            "calls",
            "responses",
            "options",
            "retries",
            "auth",
            "oauth",
            "signing",
            "errors",
            "agent_tools",
            "code_mode",
            "generate",
        ),
        strict=True,
    ):
        assert_output(run_python(project.root, f"{script}.py"), name=role)
    assert_output(run_tests(project.root, "test_client.py"), name="pytest")


def test_fastapi_entrypoint(tmp_path: Path) -> None:
    """Serve the generated entrypoint with the stubs generation writes once, an implementation, and broken modules.

    Generation keeps the modules of the user's; the entrypoint names a missing module or class, lets the error of a
    missing dependency through, and refuses a method that cannot take its route's arguments as it starts.
    """
    # The stubs import flags_models, the models package this run writes beside them and does not store.
    report, stubs = fastapi_entrypoint_report(tmp_path)
    assert_output(report, name="report")
    assert_generated_modules_output(stubs, name="stubs")


@pytest.mark.parametrize(
    ("mode", "dependency"), [("sync", "SessionDep"), ("async", "AsyncSessionDep")], ids=["sync", "async"]
)
def test_fastapi_dependencies(mode: str, dependency: str, tmp_path: Path) -> None:
    """Resolve a session for each request: shared with a route dependency, closed after a stream, and overridable.

    A request that `authorize` refuses opens none, and `create_app` refuses a service whose method takes no session.
    """
    settings = {
        "server_handler_mode": mode,
        "server_dependency_arguments": {"tag:items": {"db": f"app.deps.{dependency}"}},
    }
    assert_output(fastapi_dependencies_report(tmp_path, "server-dependencies.yaml", f"serve_{mode}.py", **settings))


def test_fastapi_path_dependency(tmp_path: Path) -> None:
    """Load the row a path names in a dependency named like the path parameter it reads, and keep the path."""
    settings = {"server_dependency_arguments": {"tag:items": {"item": "app.deps.ItemDep"}}}
    assert_output(fastapi_dependencies_report(tmp_path, "server-path-dependency.yaml", "serve_path.py", **settings))


def test_fastapi_readme_examples(tmp_path: Path) -> None:
    assert_output(readme_examples_report(tmp_path))


def test_fastapi_required_discriminator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Return an HTTP result whose model takes the discriminator its schema requires from its default."""
    monkeypatch.chdir(tmp_path)
    shutil.copy2(DATA / "generation_platform/fastapi/required-discriminator.yaml", tmp_path / "openapi.yaml")
    (tmp_path / "repro").mkdir()
    (tmp_path / "repro/__init__.py").touch()
    run_main_with_args([
        *("--input", "openapi.yaml", "--input-file-type", "openapi", "--openapi-scopes", "schemas", "api"),
        *("--output-model-type", "pydantic_v2.BaseModel", "--target-python-version", "3.11"),
        *("--target-pydantic-version", "2.14", "--formatters", "builtin", "--generate-server", "fastapi"),
        *("--output", "repro/models.py", "--server-output", "repro/server", "--server-package", "repro.server"),
        *("--server-model-package", "repro.models", "--use-default"),
    ])
    with generated_root(tmp_path, "repro"):
        server, models = import_generated("repro.server"), import_generated("repro.models", copied=True)
        items = service(
            server.services.ItemsService,
            Recorder(),
            get_items=lambda: server.HTTPResult(409, models.Busy(detail="Try again")),
        )
        response = TestClient(server.create_app(items=items)).get("/items")
    assert_output(f"{response.status_code} {response.headers['content-type']} {response.text}\n")


@pytest.mark.parametrize("output", ["src/app/server", "my src/app/server"], ids=["src", "src-with-space"])
def test_fastapi_run_commands(
    output: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    shutil.copy2(DATA / "generation_platform/fastapi/pets.yaml", tmp_path / "pets.yaml")
    capsys.readouterr()
    run_main_with_args([
        *("--input", "pets.yaml", "--input-file-type", "openapi", "--output", f"{output.rpartition('/')[0]}/models.py"),
        *("--target-python-version", "3.11", "--openapi-scopes", "schemas", "api", "--disable-timestamp"),
        *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--generate-server", "fastapi"),
        *("--server-output", output, "--server-package", "app.server", "--server-model-package", "app.models"),
    ])
    report = run_commands_report(tmp_path, capsys.readouterr().err)
    assert_output(report)
