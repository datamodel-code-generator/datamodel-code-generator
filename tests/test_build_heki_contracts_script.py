"""Tests for heki's contracts of the package, written by hand, and held against today's findings.

heki is a development dependency: the ``heki`` dependency group, which ``dev`` includes and of CI only the ``heki`` tox
environment installs, so the tests that run it need the ``heki`` capability. ``scripts/heki.toml`` holds the settings
and includes the contracts of ``scripts/heki_contracts/``, by family; ``scripts/heki_baseline.toml`` records today's
findings, which only shrink (``scripts/check_ratchets.py`` counts their sites). Where a contract depends on a record of
the repository that heki cannot read (the fact rows, the builder homes, the run-state classes), a test here holds it to
that record.

The project checks at the end hold what heki's contracts held until heki 0.29.0, which has no key for them: a call
target with an argument list (``stacklevel``, a builder's keyword mark, a ``module=`` or ``construct=`` argument),
``unlisted-dict-keys``, ``inherited-contract-entries`` and ``protocol-subclasses``.
They read the code as it is: the source model of the package, its classes, and the calls and writes
``heki inspect --project`` lists. The sites allowed today are tables the ratchet counts (``allowlist:<NAME>``), so
they only shrink. The cuts at ``#`` are the ``hash-split`` source rule of scripts/check_source_rules.py again.
"""

from __future__ import annotations

import ast
import functools
import inspect
import json
import pkgutil
import re
import shutil
import subprocess
import sysconfig
import warnings
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import pytest
import tomllib

from scripts import _package_classes as package_classes
from scripts import check_ratchets
from scripts._decision_home_reads import default_repo, held_parse_methods
from scripts.decision_homes import BUILDER_HOMES, Mark
from scripts.fact_tables import (
    ATTRIBUTE_FACTS,
    Access,
    AttributeFact,
    Fact,
    FactKind,
    RenderFact,
    holds_render_facts,
)
from scripts.where import PACKAGE as PACKAGE_NAME
from scripts.where import Page, Repo
from tests.capabilities import needs
from tests.conftest import assert_output
from tests.test_check_ratchets_script import _repository, _stable

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from scripts._source_model import SourceModule

pytestmark = pytest.mark.xdist_group("where-repo")
"""`scripts/where.py` parses the package and the scripts once per process (`Repo`)."""
ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "scripts" / "heki.toml"
CYCLES_CONFIG = ROOT / "scripts" / "heki_cycles.toml"
THIRD_PARTY_CONFIG = ROOT / "scripts" / "heki_third_party.toml"
TESTS_CONFIG = ROOT / "scripts" / "heki_tests.toml"
MAIN = CONTRACTS.read_text(encoding="utf-8")
"""heki's configuration, written by hand: the settings, the defaults table of each kind and the files it includes."""
HAND_WRITTEN = CONTRACTS.parent / "heki_contracts"
"""The files of contracts written by hand, which scripts/heki.toml includes."""
ENTRY_SETTINGS = ("unmatched-contract-entries",)
"""The ``[lint]`` settings of what an entry that names nothing is."""
BASELINE = ROOT / "scripts" / "heki_baseline.toml"
PACKAGE = "src/datamodel_code_generator"

SEEDED_PYPROJECT = '[project]\nname = "seeded"\nrequires-python = ">=3.11"\n'
"""The project file of a seeded package."""
HEKI_SEEDED = Path(__file__).parent / "data" / "heki_seeded"
"""Seeded packages, each a ``src/`` tree whose modules say in their docstrings what the contracts report there."""


def _contracts_file(path: Path, contracts: Iterable[str], *, unmatched: bool = False) -> None:
    """Write ``contracts`` with the defaults tables of scripts/heki.toml, so their findings fail the run as there.

    With ``unmatched``, an entry that names nothing is what scripts/heki.toml makes it too; else it is ignored, since a
    seeded package has few of the names the contracts list and heki reports each other one beside the findings.
    """
    settings = tomllib.loads(MAIN)["lint"] if unmatched else dict.fromkeys(ENTRY_SETTINGS, "ignore")
    lint = ["[lint]", *(f"{key} = {json.dumps(settings[key])}" for key in ENTRY_SETTINGS), ""]
    defaults = [block for block in re.split(r"\n(?=\[)", MAIN) if block.partition("\n")[0].endswith("-defaults]")]
    path.write_text("\n".join([*lint, *contracts, *defaults]), encoding="utf-8")


def _seeded_contracts(path: Path) -> Path:
    """Write the contracts of the repository to ``path/heki.toml`` with unmatched entries ignored, and return it.

    The files it includes go beside it, also with unused allowances ignored.

    A seeded package has few of the classes and keys the contracts name, so the entries naming the others would be
    errors of their own, which fail the run whatever it finds; so would the allowances of the functions it lacks.
    """
    main = tomllib.loads(MAIN)
    unmatched = f'unmatched-contract-entries = "{main["lint"]["unmatched-contract-entries"]}"\n'
    for name, text in [("heki.toml", MAIN.replace(unmatched, 'unmatched-contract-entries = "ignore"\n', 1))] + [
        (name, (CONTRACTS.parent / name).read_text(encoding="utf-8")) for name in main["include"]
    ]:
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(
            text.replace('unused-allowances = "error"\n', 'unused-allowances = "ignore"\n'), encoding="utf-8"
        )
    return path / "heki.toml"


def _toml_value(value: object) -> str:
    """Return a TOML string, inline table or array of them (the keys of a hand-written table)."""
    match value:
        case dict():
            return "{ " + ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items()) + " }"
        case list() | tuple():
            return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    return json.dumps(value)


def _heki(*args: str, cwd: Path, config: Path = CONTRACTS, target: str = "src") -> subprocess.CompletedProcess[str]:
    """Run heki of the environment (the heki dependency group installs it), with the contracts of the repository."""
    heki = shutil.which("heki", path=sysconfig.get_path("scripts")) or "heki"
    command = [heki, "check", "--config", str(config), *args, target]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


@pytest.mark.allow_direct_assert("an older heki must stop with a clear error, not be stored as an expected output")
def test_the_contracts_require_the_pinned_heki() -> None:
    assert tomllib.loads(MAIN)["required-version"] == f">={check_ratchets.heki_pin(ROOT)}"


@needs("heki")
@pytest.mark.allow_direct_assert("the guard of the contracts must fail the test, not be stored as an expected output")
def test_the_package_has_no_heki_finding_beyond_the_baseline(tmp_path: Path) -> None:
    """No heki finding in src/ is missing from the baseline, and every entry still counts what heki finds.

    A shrink-update of a copy of the baseline fails on a new finding and rewrites an entry the code no longer reaches.
    """
    baseline = tmp_path / BASELINE.name
    shutil.copyfile(BASELINE, baseline)

    result = _heki("--baseline", str(baseline), "--update-baseline", "--output-format", "full", cwd=ROOT)

    assert result.returncode == 0, (
        "heki findings the baseline does not record: keep the write, read or call inside its owners "
        "(scripts/heki_contracts/ holds the contracts); for a read of the "
        "environment (EFF201), key the decision on an option or a static rule (the help of each report). If the "
        "findings only moved "
        "(a function was renamed or moved), delete scripts/heki_baseline.toml and run heki check --config "
        "scripts/heki.toml --baseline scripts/heki_baseline.toml --update-baseline src; allowlist:heki-baseline "
        "of scripts/check_ratchets.py must not rise\n" + result.stdout + result.stderr
    )
    assert baseline.read_text(encoding="utf-8") == BASELINE.read_text(encoding="utf-8"), (
        "baseline entries the code no longer reaches: run heki check --config scripts/heki.toml --baseline "
        "scripts/heki_baseline.toml --update-baseline src\n" + result.stderr
    )


@needs("heki")
@pytest.mark.parametrize(
    ("config", "target"),
    [
        pytest.param(CYCLES_CONFIG, "scripts", id="scripts-cycles"),
        pytest.param(THIRD_PARTY_CONFIG, ".", id="third-party-private"),
        pytest.param(TESTS_CONFIG, ".", id="tests-patch-dict"),
    ],
)
@pytest.mark.allow_direct_assert("the guard of the contracts must fail the test, not be stored as an expected output")
def test_repository_heki_guards_report_no_findings(config: Path, target: str) -> None:
    result = _heki("--output-format", "full", cwd=ROOT, config=config, target=target)
    assert result.returncode == 0, result.stdout + result.stderr


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_cycles_detects_module_and_function_cycles(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "__init__.py").write_text("", encoding="utf-8")
    (scripts_dir / "a.py").write_text("from scripts import b\nVALUE = b.VALUE\n", encoding="utf-8")
    (scripts_dir / "b.py").write_text("VALUE = 1\n", encoding="utf-8")
    assert _heki(cwd=tmp_path, config=CYCLES_CONFIG, target="scripts").returncode == 0

    (scripts_dir / "b.py").write_text("from scripts import a\nVALUE = 1\n", encoding="utf-8")
    module_cycle = _heki(cwd=tmp_path, config=CYCLES_CONFIG, target="scripts")
    assert module_cycle.returncode != 0
    assert "IMP101" in module_cycle.stdout

    (scripts_dir / "b.py").write_text(
        "def load():\n    from scripts import a\n    return a\nVALUE = 1\n", encoding="utf-8"
    )
    function_cycle = _heki(cwd=tmp_path, config=CYCLES_CONFIG, target="scripts")
    assert function_cycle.returncode != 0
    assert "IMP101" in function_cycle.stdout

    (scripts_dir / "b.py").write_text(
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from scripts import a\nVALUE = 1\n",
        encoding="utf-8",
    )
    typing_cycle = _heki(cwd=tmp_path, config=CYCLES_CONFIG, target="scripts")
    assert typing_cycle.returncode != 0
    assert "IMP101" in typing_cycle.stdout


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_third_party_detects_private_imports(tmp_path: Path) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "__init__.py").write_text("", encoding="utf-8")
    (tests_dir / "test_ok.py").write_text(
        "import _collections_abc\nimport _typeshed\nfrom model._gen import X\n"
        "from hypothesis_jsonschema._from_schema import from_schema\n",
        encoding="utf-8",
    )
    assert _heki(cwd=tmp_path, config=THIRD_PARTY_CONFIG, target=".").returncode == 0

    (tests_dir / "test_bad.py").write_text(
        "import importlib\nfrom typing import TYPE_CHECKING\nimport dependency._cache\n"
        "from dependency._internal.store import Store\nfrom _dependency_core import value\n"
        "importlib.import_module('dependency._lazy')\nif TYPE_CHECKING:\n    from third._tc import T\n",
        encoding="utf-8",
    )
    result = _heki(cwd=tmp_path, config=THIRD_PARTY_CONFIG, target=".")
    assert result.returncode != 0
    assert result.stdout.count("IMP201") == 5


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_tests_detects_patch_dict_calls(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "__init__.py").write_text("", encoding="utf-8")
    (tests_dir / "test_ok.py").write_text(
        "import sys\ndef test_ok(monkeypatch):\n    monkeypatch.setitem(sys.modules, 'x', None)\n",
        encoding="utf-8",
    )
    assert _heki(cwd=tmp_path, config=TESTS_CONFIG, target=".").returncode == 0

    (tests_dir / "test_bad.py").write_text(
        "import sys\nimport unittest.mock\nfrom unittest.mock import patch as patcher\n"
        "from pytest_mock import MockerFixture\n"
        "def test_a():\n    with patcher.dict(sys.modules, {'a': None}): pass\n"
        "def test_b():\n    with unittest.mock.patch.dict('sys.modules', {'b': None}): pass\n"
        "def test_c(mocker: MockerFixture):\n    mocker.patch.dict(sys.modules, {'c': None})\n",
        encoding="utf-8",
    )
    result = _heki(cwd=tmp_path, config=TESTS_CONFIG, target=".")
    assert result.returncode != 0
    assert result.stdout.count("MUT204") == 3


RUN = ("MUT201", "Model.fields", "fields")
ENVIRONMENT = ("EFF201", "no-environment-reads:reads-environment", "no-environment-reads")
DECISION = ("EFF201", "decisions-read-final-facts:reads:Model.name", "decisions-read-final-facts")
GLUE = ("EFF201", "pass-glue:Parser.state", "pass-glue")
UNKNOWN_KIND = ("EFF201", "new-boundary:Model.fields", "new-boundary")
ANY_CONTRACT = ("MUT205", "*", "")
"""Baseline entries as (rule, target, contract): a write, a read of the environment, a read of a render fact in a
decision, a write between the passes, a boundary of a kind the counter has no key and no help for, and a write of a
key that holds for every contract of its kind (no contract named)."""


def _baseline(sites: dict[tuple[str, str, str], int]) -> str:
    """Return a baseline of version 7 with an entry of each (rule, target, contract) and its count of sites."""
    entries = "".join(
        f'  {{ path = "src/pkg/a.py", qualname = "run", rule_code = "{rule}", target = \'{target}\', count = {count}'
        + (f', contracts = ["{contract}"]' if contract else "")
        + " },\n"
        for (rule, target, contract), count in sites.items()
    )
    return f'version = 7\nwritten-by = "0.16.0"\nentries = [\n{entries}]\n'


RATCHET_CASES: dict[str, tuple[str | None, str]] = {
    "grows": (_baseline({RUN: 1}), _baseline({RUN: 3})),
    "shrinks": (_baseline({RUN: 3}), _baseline({RUN: 1})),
    "environment-swap": (_baseline({RUN: 2, ENVIRONMENT: 1}), _baseline({RUN: 1, ENVIRONMENT: 2})),
    "glue-and-decision-boundaries": (
        _baseline({RUN: 1, ENVIRONMENT: 1}),
        _baseline({RUN: 1, ENVIRONMENT: 1, DECISION: 1, GLUE: 1}),
    ),
    "kind-swap": (_baseline({RUN: 1, ENVIRONMENT: 1, DECISION: 1}), _baseline({RUN: 1, ENVIRONMENT: 2})),
    "kind-moves": (
        _baseline({RUN: 1, ENVIRONMENT: 1, DECISION: 1, GLUE: 1}),
        _baseline({RUN: 1, DECISION: 2, GLUE: 1}),
    ),
    "effect-boundaries-shrink": (
        _baseline({RUN: 1, ENVIRONMENT: 1, DECISION: 1, GLUE: 1}),
        _baseline({RUN: 1, DECISION: 1, GLUE: 1}),
    ),
    "unknown-boundary-kind": (_baseline({RUN: 1, ENVIRONMENT: 1}), _baseline({RUN: 1, UNKNOWN_KIND: 1})),
    "any-contract": (_baseline({RUN: 2}), _baseline({RUN: 1, ANY_CONTRACT: 1})),
    "unreadable": (None, "version = 7\n[[entries]\n"),
    "no-contracts": (
        None,
        _baseline({RUN: 1}).replace("version = 7", "version = 5").replace(', contracts = ["fields"]', ""),
    ),
}
"""Baselines of the base and the head revision (``None``: the base has none) whose counts the ratchet compares."""


@needs("heki")
@pytest.mark.parametrize("case", RATCHET_CASES)
def test_the_ratchet_counts_the_baseline_per_contract(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """scripts/check_ratchets.py counts the sites ``heki baseline summary`` gives per contract.

    The sites of each kind of effect boundary count under a key of their own and the rest under one key, so a site of
    one kind cannot pay for another. A baseline the summary refuses, or whose entries name no contract (a version
    before 7), is unreadable, and so is a boundary of a kind the counter has no help for: both fail. An entry that
    names no contract counts with the rest where the summary says it holds for every contract of its kind
    (``any_contract``, from heki 0.29.0); elsewhere it is unreadable too.
    """
    base, head = RATCHET_CASES[case]
    for name in ("GITHUB_EVENT_NAME", "GITHUB_REF"):
        monkeypatch.delenv(name, raising=False)
    baseline = check_ratchets.HEKI_BASELINE
    repository = _repository(tmp_path, {baseline: base} if base else {}, {baseline: head})
    monkeypatch.chdir(repository)

    code = check_ratchets.main(["--base", "base", "--enforce"])

    assert_output(f"exit status {code}\n{_stable(capsys.readouterr().out)}")


MODULE_LEVEL_CYCLES = """\
[lint]
select = ["IMP101"]
fail = ["IMP101"]

[imports]
cycle-edges = ["body"]
"""
"""heki's ``IMP101`` over the imports that run while their modules load, which the package holds to no cycle whatever
the baseline of the contracts keeps: such a cycle inside a group of modules that already import each other adds no
report of the contracts, which report a group once."""


@needs("heki")
@pytest.mark.allow_direct_assert("the guard of the package must fail the test, not be stored as an expected output")
def test_the_package_has_no_import_cycle_that_runs_while_its_modules_load(tmp_path: Path) -> None:
    config = tmp_path / "module_level_cycles.toml"
    config.write_text(MODULE_LEVEL_CYCLES, encoding="utf-8")

    result = _heki("--output-format", "full", cwd=ROOT, config=config)

    assert result.returncode == 0, (
        "an import here runs while its module loads and closes an import cycle; move what its modules share into a "
        "module that imports none of them\n" + result.stdout + result.stderr
    )


def _seeded(case: str, path: Path) -> Path:
    """Write the seeded package ``case`` of `HEKI_SEEDED` to ``path`` with its project file and an empty baseline.

    The fixtures are stored as ``.py.txt`` so that no scan reads them as package code; they are written as ``.py``, and
    every directory of modules gets the empty ``__init__.py`` the fixtures leave out.
    """
    for source in sorted((HEKI_SEEDED / case).rglob("*.py.txt")):
        target = path / source.relative_to(HEKI_SEEDED / case).with_suffix("")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    for package in sorted({target.parent for target in path.rglob("*.py")}):
        (package / "__init__.py").touch()
    (path / "pyproject.toml").write_text(SEEDED_PYPROJECT, encoding="utf-8")
    (path / BASELINE.name).write_text("version = 3\n", encoding="utf-8")
    return path


def _write_seeded_files(path: Path, files: dict[str, str]) -> None:
    """Write an inline seeded package and its scripts directory."""
    for name, text in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (path / "scripts").mkdir()


def _written(target: str, message: str) -> str:
    """Return the target of a report, or the attribute it writes where the target takes whole classes."""
    written = re.search(r" writes `([^`]+)`", message) if 'attributes = "*"' in target else None
    return written[1] if written else target


def _reports(result: subprocess.CompletedProcess[str]) -> str:
    """Return the exit code and the reports of a heki run with JSON output as stored text, with each site count.

    A run that refuses its configuration writes one ``error`` object instead of a list of reports: its error line is
    the output.
    """
    document = json.loads(result.stdout)
    found = sorted(
        (
            Path(item["path"]).as_posix(),
            item["line"],
            item["rule_code"],
            item["qualname"],
            _written(item["target"], item["message"]),
            item.get("sites"),
        )
        for item in (document if isinstance(document, list) else [])
    )
    errors = [f"{line}\n" for line in result.stderr.splitlines() if line.startswith("error:")]
    return f"exit: {result.returncode}\n" + "".join([
        *errors,
        *(
            f"{path}:{line}: {rule} {qualname} {target}{f' ({sites} sites)' if sites else ''}\n"
            for path, line, rule, qualname, target, sites in found
        ),
    ])


@needs("heki")
@pytest.mark.parametrize("case", ["fact_writes", "import_cycles", "shared_objects"])
def test_heki_reports_the_seeded_violations(tmp_path: Path, case: str) -> None:
    _seeded(case, tmp_path)

    result = _heki(
        "--baseline", BASELINE.name, "--output-format", "json", cwd=tmp_path, config=_seeded_contracts(tmp_path)
    )

    assert_output(_reports(result))


@needs("heki")
def test_the_module_level_guard_reports_only_the_cycle_that_runs_while_its_modules_load(tmp_path: Path) -> None:
    (config := tmp_path / "module_level_cycles.toml").write_text(MODULE_LEVEL_CYCLES, encoding="utf-8")

    assert_output(_reports(_heki("--output-format", "json", cwd=_seeded("import_cycles", tmp_path), config=config)))


LAYER_FIXTURES = Path(__file__).parent / "data" / "architecture_boundaries"
SEEDED_LAYERS = {
    "entrypoint/forbidden.py": "_facade.py",
    "parser/forbidden.py": "parser/seeded.py",
    "parser_passes/forbidden.py": "parser/_passes/seeded.py",
    "parser_core/forbidden.py": "parser/_intersection.py",
    "facts/forbidden.py": "parser/_facts.py",
    "schema_graph/forbidden.py": "parser/_schema_graph.py",
    "config/forbidden.py": "config.py",
    "input_model/forbidden.py": "input_model.py",
    "reference/forbidden.py": "reference.py",
    "output_model/forbidden.py": "model/pydantic_v2/seeded.py",
    "shared_model/forbidden.py": "model/union.py",
    "shared_model/allowed.py": "model/types.py",
    "shared_model_dynamic_import/forbidden.py": "model/base.py",
    "shared_model_dynamic_import/allowed.py": "model/enum.py",
    "model_composition/allowed.py": "model/__init__.py",
    "shared/forbidden.py": "seeded_shared.py",
    "target/forbidden.py": "_target_config.py",
    "requirements/forbidden.py": "_requirements.py",
    "constraints/forbidden.py": "_constraint_applicability.py",
    "regex/forbidden.py": "_regex_syntax.py",
    "runtime/forbidden.py": "_runtime/seeded.py",
    "unjudged_dynamic_import/forbidden.py": "parser/dynamic.py",
    "unreadable/import.py.txt": "parser/unreadable.py",
}
"""The fixtures of the layers (``tests/data/architecture_boundaries``), each placed at a module of its layer."""
SEEDED_LAYER_STUBS = (
    "__init__.py",
    "_api_generation.py",
    "_api_types.py",
    "_format_types.py",
    "_json_schema.py",
    "_runtime/__init__.py",
    "_runtime/client.py",
    "_source.py",
    "_target_documents.py",
    "enums.py",
    "format.py",
    "imports.py",
    "model/dataclass.py",
    "model/field_name.py",
    "model/msgspec.py",
    "model/output.py",
    "model/pydantic_base.py",
    "model/pydantic_v2/__init__.py",
    "model/pydantic_v2/base_model.py",
    "model/typed_dict.py",
    "parser/__init__.py",
    "parser/_graph.py",
    "parser/_passes/__init__.py",
    "parser/base.py",
    "parser/generation.py",
    "parser/jsonschema.py",
    "parser/mcp.py",
    "parser/openapi.py",
    "types.py",
)
"""The empty modules the fixtures import: heki judges an import of a module the package has."""
SEEDED_LAYER_DEFINITIONS = {
    "_format_types.py": (
        "class PythonVersion:\n    has_typed_dict_closed = True\n    has_typed_dict_non_required = True\n\n"
        "    def _meets(self, construct):\n        return True\n"
    ),
    "_requirements.py": "\n\ndef python_target_meets(construct, version_key):\n    return True\n",
    "enums.py": "class DataModelType:\n    MsgspecStruct = 'msgspec.Struct'\n",
    "model/base.py": (
        "\n\nclass DataModel:\n    PLAIN_PATTERN_ROOT_TYPES = ()\n\n"
        "    def __init__(self):\n        self._internal_template_data = {}\n\n"
        "    def _append_internal_template_data(self, key, value):\n        pass\n\n\n"
        "class DataModelFieldBase:\n    pass\n"
    ),
    "model/pydantic_v2/base_model.py": (
        "from datamodel_code_generator.model.base import DataModel, DataModelFieldBase\n"
        "from datamodel_code_generator.types import DataTypeManager as NeutralDataTypeManager\n\n\n"
        "class BaseModel(DataModel):\n    SCHEMA_RUNTIME_VALIDATION_HELPERS_TEMPLATE_FILE_PATH = ''\n\n\n"
        "class DataModelField(DataModelFieldBase):\n    def is_pydantic_extra_field(self):\n        return False\n\n\n"
        "class DataTypeManager(NeutralDataTypeManager):\n    pass\n"
    ),
    "types.py": "class DataTypeManager:\n    pass\n",
    "model/typed_dict.py": "class TypedDict:\n    pass\n",
    "parser/base.py": (
        "class Parser:\n    _diagnostic_source_path = None\n    _formatter_cwd = None\n\n"
        "    def _dispose(self):\n        pass\n"
    ),
}
"""The definitions the architecture contracts name, appended to the modules of the seeded package that hold them.

A target names only what a class has, so the classes define each name the contracts list for them.
"""


@needs("heki")
def test_heki_reports_the_imports_that_cross_a_layer(tmp_path: Path) -> None:
    """Each import or read a layer may not make is a finding, however it is written; one heki cannot name is one too.

    The import boundaries and the architecture contracts are those of ``scripts/heki_contracts/layers.toml``.
    A read of a member only a backend reads, a backend named by module, an output family selected, a module of
    ``sys.modules`` read by shared model code and a private member of a parser reached from the entry point are
    findings, through ``getattr`` and ``hasattr`` too, and on a value heki cannot tie to a class by name. An import
    counts in a function, under ``TYPE_CHECKING``, guarded and by name (``importlib.import_module`` with a constant,
    an alias, a relative name and its package, ``__import__``); a by-name import of a name the code does not fix is
    ``IMP202``. The ``allowed.py`` fixtures and the composition root give none; a call of a name bound to
    ``importlib`` on one branch and to another module on the other may be
    ``importlib.import_module``: an ``IMP202`` too.
    """
    found = _layer_import_reports(tmp_path, SEEDED_LAYER_STUBS, SEEDED_LAYERS)

    assert_output(found)


ROOT_IMPORT_FIXTURES = {
    "__init__.py": "__init__.py",
    "__main__.py": "__main__.py",
    "body.py": "body.py",
    "errors.py": "errors.py",
    "leaf.py": "_caches.py",
    "shadowed.py": "shadowed.py",
    "star.py": "_scc.py",
    "sub/__init__.py": "parser/__init__.py",
    "sub/module.py": "parser/module.py",
}
"""The package of the ``root_import`` fixture, each module at a module the root-import boundary names as importer."""


@needs("heki")
def test_heki_reports_every_import_of_the_package_root_and_main(tmp_path: Path) -> None:
    """No module below the root imports the root or ``__main__``, in any import form; its submodules may be read.

    The fixture is the package of the former checker rule: relative imports two levels up, a star import, a name the
    root binds to shadow a submodule, a name its ``__getattr__`` serves and by-name imports. Each import of a name of
    the root or of ``__main__`` is ``IMP201`` or ``IMP202``, and a read of a root name through a submodule import
    ``MUT204``, in a module of only a body and in ``__main__`` too; the root's own re-exports give none.
    """
    places = {
        f"root_import/datamodel_code_generator/{fixture}": place for fixture, place in ROOT_IMPORT_FIXTURES.items()
    }
    found = _layer_import_reports(tmp_path, (), places)

    assert_output(found)


def _layer_import_reports(tmp_path: Path, stubs: tuple[str, ...], places: dict[str, str]) -> str:
    """Place the fixtures at modules of their layers and return the findings of the layer contracts as stored text."""
    package = tmp_path / PACKAGE
    for stub in stubs:
        (package / stub).parent.mkdir(parents=True, exist_ok=True)
        (package / stub).write_text("", encoding="utf-8")
    for fixture, place in places.items():
        (package / place).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(LAYER_FIXTURES / fixture, package / place)
    for place, definitions in SEEDED_LAYER_DEFINITIONS.items():
        if (package / place).is_file():
            with (package / place).open("a", encoding="utf-8") as module:
                module.write(definitions)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [(HAND_WRITTEN / "layers.toml").read_text(encoding="utf-8")])

    result = _heki("--output-format", "json", cwd=tmp_path, config=contracts)

    found = sorted(
        (Path(item["path"]).relative_to(PACKAGE).as_posix(), item["line"], item["rule_code"], item["target"])
        for item in json.loads(result.stdout)
    )
    return f"exit: {result.returncode}\n" + "".join(
        f"{path}:{line}: {rule} {target}\n" for path, line, rule, target in found
    )


def _key_row(owner: str, attribute: str, kind: FactKind, access: Access = Access.DICT_KEY) -> AttributeFact:
    """Return a row of `SEEDED_KEY_ROWS`: a fact or presentation row with its facts, else one with none."""
    facts = {FactKind.FACT: (Fact.FIELD_TYPES,), FactKind.PRESENTATION: (RenderFact.IMPORT_ALIASES,)}.get(kind, ())
    return AttributeFact(owner, attribute, kind, facts, access=access)


SEEDED_KEY_ROWS = [
    _key_row("DataType", "type", FactKind.FACT, Access.ATTRIBUTE),
    _key_row("DataModel", "fields", FactKind.FACT, Access.ATTRIBUTE),
    _key_row("DataModelFieldBase", "name", FactKind.FACT, Access.ATTRIBUTE),
    _key_row("Reference", "path", FactKind.FACT, Access.ATTRIBUTE),
    _key_row("DataType", "_LISTED_KEY", FactKind.PRESENTATION),
    _key_row("DataType", "_BOOKKEEPING_KEY", FactKind.BOOKKEEPING),
    _key_row("DataType", "_GONE_KEY", FactKind.PRESENTATION),
    _key_row("DataType", "_GONE_BOOKKEEPING_KEY", FactKind.BOOKKEEPING),
    _key_row("DataType", "_READ_ONLY_KEY", FactKind.CACHE),
    _key_row("DataModel", "gone_cached", FactKind.CACHE, Access.CACHED_PROPERTY),
    _key_row("DataType", "gone_attribute", FactKind.PRESENTATION, Access.ATTRIBUTE),
    _key_row("Enum", "fields", FactKind.FACT, Access.ATTRIBUTE),
]
"""Rows for the seeded package: one attribute of each owner, a presentation and a bookkeeping key that a pass writes,
and six rows that name nothing their owner has: a presentation key and a bookkeeping key no code writes, a cache key
only read, a cached property no class declares, an attribute no class declares and one only a base class declares."""


@pytest.mark.allow_direct_assert("the contracts' attribution must fail the test, not be stored as an expected output")
def test_record_contracts_judge_the_scope_that_makes_the_access() -> None:
    """Builders, held parse methods, dispatch tables, fact rows and store members are judged where they are used.

    A call handed to a private helper is the helper's, not its caller's, as the baseline records it by the scope that
    holds it; a write is the function's that makes it, as heki names it with lexical attribution. A table that sets
    no attribution takes the one of the defaults table of its kind.
    """
    judged = [
        (name, table.get("attribution", check_ratchets.heki_tables(f"{kind}-defaults")[0].get("attribution")))
        for kind in ("call-owners", "read-owners", "write-owners")
        for table in check_ratchets.heki_tables(kind)
        if (name := str(table["name"])).startswith((
            "builder:",
            "held:",
            "table:",
            "graph-",
            "hook-writes",
            "store-op",
            "store-call:",
            "store-read:",
            "store-write:",
        ))
    ]

    assert {name.partition(":")[0] for name, _ in judged} == {
        "graph-builder",
        "graph-class-names",
        "graph-getters",
        "graph-writes",
        "hook-writes",
        "store-op",
        "store-call",
        "store-read",
        "store-write",
        "builder",
        "held",
        "table",
    }
    assert [name for name, attribution in judged if attribution != "lexical"] == []


SEEDED_KINDS = f"{PACKAGE_NAME}.parser.kinds"
SEEDED_BUILDERS = {
    ("read-owners", "table:definition"): {
        "targets": [f"{SEEDED_KINDS}.KindsHost._TABLE", f"{SEEDED_KINDS}.Parser._TABLE"],
        "allowed_readers": [f"{SEEDED_KINDS}.Parser.parse_site.*", f"{SEEDED_KINDS}.typed"],
    },
    ("call-owners", "held:parse-methods"): {
        "targets": [
            f"{SEEDED_KINDS}.Parser._build_array",
            f"{SEEDED_KINDS}.Parser._build_default",
            f"{SEEDED_KINDS}.KindsHost._build_enum",
            f"{SEEDED_KINDS}.Parser._build_enum",
            f"{SEEDED_KINDS}._shared",
        ],
        "allowed_callers": [
            f"{SEEDED_KINDS}.<module>",
            {"modules": [SEEDED_KINDS], "names": ["Parser"], "exclude": [f"{SEEDED_KINDS}.Parser.?*"]},
        ],
    },
    ("call-owners", "builder:reference"): {
        "targets": [f"{PACKAGE_NAME}.model.Ref"],
        "allowed_callers": [f"{PACKAGE_NAME}.model.name_model.*"],
    },
}
"""The builder contracts of decisions.toml over the seeded package ``builders``: a dispatch table, also as the member of
a host Protocol, read by its builder and a scope that only asks it for ``typed_children``; the parse methods its
entries hold, the Protocol's one too; and a marked output, built by its builder."""


@needs("heki")
def test_heki_reports_what_bypasses_a_builder_home(tmp_path: Path) -> None:
    """A parse method called outside its tables, a table read outside its builder, a marked output built elsewhere.

    Those are findings; the builders and their parts are none, and so are a call with a mark that binds a parameter to
    a constant, which a project test holds (`test_keyword_marks_are_made_only_by_their_builders`).
    """
    _seeded("builders", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(
        contracts,
        [_hand_written_table("decisions.toml", kind, name, **keys) for (kind, name), keys in SEEDED_BUILDERS.items()],
    )

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


def _hand_written_table(file: str, kind: str, name: str, **changes: object) -> str:
    """Return the contract ``name`` of a hand-written file of `HAND_WRITTEN` with ``changes`` in place of its keys.

    The ``lambda-parameters`` tables of the file come with it: they type the lambdas the contract judges.
    """
    document = tomllib.loads((HAND_WRITTEN / file).read_text(encoding="utf-8"))
    (table,) = [table for table in document[kind] if table["name"] == name]
    keys = {**table, **{key.replace("_", "-"): value for key, value in changes.items()}}
    return "\n".join(
        f"[[{table_kind}]]\n" + "".join(f"{key} = {_toml_value(value)}\n" for key, value in items.items())
        for table_kind, items in [
            (kind, keys),
            *(("lambda-parameters", typed) for typed in document.get("lambda-parameters", [])),
        ]
    )


@needs("heki")
def test_heki_reports_private_access_of_the_concern_modules(tmp_path: Path) -> None:
    """A concern module reads, calls or writes another class's private member only through its receiver or a Host.

    The host contracts report every other access, also by ``__dict__`` key or ``getattr`` name, and one heki cannot
    tie to a class; a module outside the concern modules is ruff's (SLF001).
    """
    _seeded("host_package", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [(HAND_WRITTEN / "host_private.toml").read_text(encoding="utf-8")])

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


@pytest.mark.allow_direct_assert("a scope that drifts from the ruff ignores must fail the test, not be stored")
def test_host_contracts_cover_the_files_where_slf001_is_off() -> None:
    """The concern modules of the host contracts (``host-concerns``) are exactly the files where ruff's SLF001 is off.

    ruff's ``banned-api`` stays enabled on all files so ``sys._getframe`` is banned there too.
    """
    lint = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]["lint"]
    ignores = lint["per-file-ignores"]
    globs = [glob for glob, rules in ignores.items() if glob.startswith("src/") and "private-member-access" in rules]
    banned_api_rules = {"TID", "TID251", "banned-api"}
    assert ({"ALL"} | banned_api_rules) & set(lint.get("select", []))
    assert "sys._getframe" in lint["flake8-tidy-imports"]["banned-api"]
    assert banned_api_rules.isdisjoint(lint.get("ignore", []))
    assert not [glob for glob, rules in ignores.items() if banned_api_rules & set(rules)]
    host = tomllib.loads((HAND_WRITTEN / "host_private.toml").read_text(encoding="utf-8"))
    concerns = host["groups"]["host-concerns"]

    def scopes(relative: str) -> tuple[bool, bool]:
        inside = relative.startswith(f"{PACKAGE}/")
        module = relative.removeprefix("src/").removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        return (
            any(fnmatchcase(relative, glob) for glob in globs),
            inside and any(fnmatchcase(module, pattern) for pattern in concerns),
        )

    named = {
        relative: scopes(f"{PACKAGE}/{relative}")
        for relative in (
            "parser/_new/x.py",
            "parser/_new/sub/y.py",
            "parser/_passes/sub/z.py",
            "parser/base.py",
            "parser/jsonschema.py",
            "model/_field_imports.py",
            "model/base.py",
        )
    }
    differing = [
        relative
        for path in sorted((ROOT / "src").rglob("*.py"))
        if len(set(scopes(relative := path.relative_to(ROOT).as_posix()))) > 1
    ]

    inside, outside = (True, True), (False, False)
    assert (named, scopes("tests/parser/_x.py"), differing) == (
        {
            "parser/_new/x.py": inside,
            "parser/_new/sub/y.py": inside,
            "parser/_passes/sub/z.py": inside,
            "parser/base.py": outside,
            "parser/jsonschema.py": outside,
            "model/_field_imports.py": inside,
            "model/base.py": outside,
        },
        outside,
        [],
    )


@needs("heki")
@pytest.mark.allow_direct_assert(
    "the rule names of the ratchet must fail the test, not be stored as an expected output"
)
def test_the_ratchet_knows_every_rule_of_the_pinned_heki() -> None:
    heki = shutil.which("heki", path=sysconfig.get_path("scripts")) or "heki"
    result = subprocess.run(
        [heki, "rule", "--all", "--output-format", "json"], capture_output=True, text=True, check=False
    )

    rules = {item["slug"]: item["code"] for item in json.loads(result.stdout)}

    assert rules == check_ratchets.HEKI_RULES, result.stderr
    assert [code for code in rules.values() if not check_ratchets.HEKI_CODE.fullmatch(code)] == []


@pytest.mark.allow_direct_assert("a stale producer must fail the test, not be stored as an expected output")
def test_shared_producers_name_a_function_the_package_defines() -> None:
    """Each producer of a ``readonly-returns`` contract names a function the package defines.

    heki 0.18.0 reports a full name that names nothing, but not a short ``Class.method`` one.
    """
    repo = Repo(ROOT, Page([], [], [], []))
    producers = {
        str(producer) for table in check_ratchets.heki_tables("readonly-returns") for producer in table["producers"]
    }

    assert producers - package_classes.package_functions(repo) == set()


DECISION_WRITER = f"{PACKAGE_NAME}.parser._phases._DecisionWriter"
"""The one writer of the decisions, over the store: what a decision calls to write."""
SEEDED_DECISION_WRITERS = (
    "decision-writer:held-null",
    "decision-writer:incomplete-defaults",
    "decision-writer:outcome",
)
"""The tables of ``scripts/heki_contracts/decisions.toml`` whose targets the seeded package defines."""


@needs("heki")
def test_heki_reports_a_decision_that_calls_the_write_of_another(tmp_path: Path) -> None:
    """A write of the decision writer is called only in the module of the decision that writes through it.

    A call from another decision's module, through a helper of another module or on an untyped receiver is a finding,
    and so is a call of ``outcome`` outside the decision phase.
    """
    _seeded("decision_writes", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(
        contracts, [_hand_written_table("decisions.toml", "call-owners", name) for name in SEEDED_DECISION_WRITERS]
    )

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


@pytest.mark.allow_direct_assert(
    "a writer method or a decision without its table must fail, not be stored as an output"
)
def test_each_decision_writes_through_the_methods_of_its_module() -> None:
    """Every public method of the decision writer has a table, and the tables name the modules of the decisions.

    ``decision-modules`` is each module that makes a ``DecisionPass``; the decision phase calls the rest.
    """
    models = {module: model for _, module, model in _modules((f"{PACKAGE_NAME}.parser",))}
    writer_module, _, writer = DECISION_WRITER.rpartition(".")
    methods = sorted(
        binding.name
        for binding in models[writer_module].bindings()
        if binding.kind == "def"
        and binding.scope.kind == "class"
        and binding.scope.code_name == writer
        and binding.name[0] != "_"
    )
    decision_pass = f"{writer_module}.DecisionPass"
    makers = sorted(
        module for module, model in models.items() if any(decision_pass in origins for _, origins in model_calls(model))
    )
    document = tomllib.loads((HAND_WRITTEN / "decisions.toml").read_text(encoding="utf-8"))
    modules = sorted(document["groups"]["decision-modules"]["entries"])
    tables = [table for table in document["call-owners"] if table["name"].startswith("decision-writer:")]
    prefix = f"{DECISION_WRITER}."
    phase = "parser._passes.decide"

    assert sorted(target.removeprefix(prefix) for table in tables for target in table["targets"]) == methods
    assert sorted(caller for table in tables for caller in table["allowed-callers"]) == sorted([
        *modules,
        f"{PACKAGE_NAME}.{phase}",
    ])
    assert modules == makers


SEEDED_DECISION_READS = {
    "pyproject.toml": SEEDED_PYPROJECT,
    f"{PACKAGE}/__init__.py": "",
    f"{PACKAGE}/types.py": (
        "class DataType:\n    def __init__(self) -> None:\n"
        "        self.type = 'str'\n        self.is_optional = False\n\n"
        "    @property\n    def admits_none(self) -> bool:\n        return self.is_optional\n"
    ),
    f"{PACKAGE}/model/__init__.py": "",
    f"{PACKAGE}/model/base.py": (
        "from datamodel_code_generator.types import DataType\n\n\n"
        "class DataModel:\n    def __init__(self) -> None:\n        self.class_name = 'Model'\n"
        "        self.data_type = DataType()\n\n\n"
        "class DataModelFieldBase:\n    def __init__(self) -> None:\n        self.extras: dict[str, object] = {}\n\n"
        "    @property\n    def has_default_factory(self) -> bool:\n        return 'default_factory' in self.extras\n"
    ),
    f"{PACKAGE}/model/helpers.py": (
        "from datamodel_code_generator.types import DataType\n\n\n"
        "def reads_render_fact(data_type: DataType) -> bool:\n    return data_type.is_optional\n\n\n"
        "def admits(data_type: DataType) -> bool:\n    return data_type.is_optional\n"
    ),
    f"{PACKAGE}/parser/__init__.py": "",
    f"{PACKAGE}/parser/_phases.py": (
        "from datamodel_code_generator.model.base import DataModel\n\n\n"
        "class _DecisionWriter:\n    def rename(self, model: DataModel) -> str:\n        return model.class_name\n"
    ),
    f"{PACKAGE}/parser/_held_null.py": (
        "from datamodel_code_generator.model.base import DataModel, DataModelFieldBase\n"
        "from datamodel_code_generator.model.helpers import admits, reads_render_fact\n"
        "from datamodel_code_generator.parser._phases import _DecisionWriter\n\n\n"
        "def reads_facts(model: DataModel, writer: _DecisionWriter) -> object:\n"
        "    writer.rename(model)\n    return model.data_type.type, model.data_type.admits_none\n\n\n"
        "def direct(model: DataModel) -> bool:\n    return model.data_type.is_optional\n\n\n"
        "def name(model: DataModel) -> str:\n    return model.class_name\n\n\n"
        "def through_a_helper(model: DataModel) -> bool:\n    return reads_render_fact(model.data_type)\n\n\n"
        "def through_a_function(model: DataModel) -> bool:\n    return admits(model.data_type)\n\n\n"
        "def untyped(data_type) -> bool:\n    return data_type.is_optional\n\n\n"
        "def factory(field: DataModelFieldBase) -> bool:\n    return field.has_default_factory\n\n\n"
        "def keyword_only(field: DataModelFieldBase) -> object:\n    return field.extras['kw_only']\n"
    ),
    f"{PACKAGE}/parser/_incomplete_defaults.py": "def decide() -> None:\n    pass\n",
}
"""A decision module that reads the facts of a model, the rendered nullability through an accessor, an accessor function
and the decision writer, whether a field names a default factory through an accessor, and render facts: directly, the
name of a model, through a helper of another module, on an untyped value and an entry of a dict attribute."""
SEEDED_RENDER_FACTS = ["DataModel.class_name", "DataModelFieldBase.extras", "DataType.is_optional"]
"""The render facts of the seeded package: a model's name, the rendered nullability of a type and the dict attribute
one of whose keys is a render fact (``extras["kw_only"]``); ``DataType.type`` is a fact final at B1."""
SEEDED_ACCESSORS = [
    f"{PACKAGE_NAME}.parser._phases._DecisionWriter",
    f"{PACKAGE_NAME}.model.base.DataModelFieldBase.has_default_factory",
    f"{PACKAGE_NAME}.model.helpers.admits",
    f"{PACKAGE_NAME}.types.DataType.admits_none",
]
"""The decision writer and the accessors of the seeded package: two members and a function."""


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_reports_a_decision_that_reads_a_render_fact(tmp_path: Path) -> None:
    """A decision reads only the facts final at B1: a render fact it reads, also through a helper, is a finding.

    Reads inside the decision writer and an accessor ``allow-calls`` lists (a member or a function) are theirs; a read
    of a render fact's attribute on an untyped value is one heki cannot tell, which it reports. An entry that holds a
    render fact makes its whole dict attribute one, as heki reads an entry as the attribute.
    """
    _write_seeded_files(tmp_path, SEEDED_DECISION_READS)
    contracts = tmp_path / "contracts.toml"
    modules = f'[groups]\ndecision-modules = ["{PACKAGE_NAME}.parser._held_null"]\n'
    boundary = _hand_written_table(
        "decisions.toml",
        "effect-boundaries",
        "decisions-read-final-facts",
        forbid_reads=SEEDED_RENDER_FACTS,
        allow_calls=SEEDED_ACCESSORS,
    )
    reads = _hand_written_table(
        "decisions.toml", "read-owners", "decisions-read-final-facts", targets=SEEDED_RENDER_FACTS
    )
    _contracts_file(contracts, [modules, boundary, reads])
    result = _heki("--output-format", "json", cwd=tmp_path, config=contracts)

    found = sorted(
        (Path(item["path"]).name, item["qualname"], item["rule_code"], item["target"])
        for item in json.loads(result.stdout)
    )
    assert (result.returncode, found) == (
        1,
        [
            ("_held_null.py", "direct", "EFF201", "decisions-read-final-facts:reads:DataType.is_optional"),
            ("_held_null.py", "direct", "MUT203", "DataType.is_optional"),
            (
                "_held_null.py",
                "keyword_only",
                "EFF201",
                "decisions-read-final-facts:reads:DataModelFieldBase.extras",
            ),
            ("_held_null.py", "keyword_only", "MUT203", "DataModelFieldBase.extras"),
            ("_held_null.py", "name", "EFF201", "decisions-read-final-facts:reads:DataModel.class_name"),
            ("_held_null.py", "name", "MUT203", "DataModel.class_name"),
            ("_held_null.py", "through_a_helper", "EFF201", "decisions-read-final-facts:reads:DataType.is_optional"),
            ("_held_null.py", "untyped", "MUT206", "is_optional"),
        ],
    ), result.stderr


SEEDED_IMPORT_WRITES = {
    "pyproject.toml": SEEDED_PYPROJECT,
    f"{PACKAGE}/__init__.py": "",
    f"{PACKAGE}/imports.py": (
        "class Imports:\n    def __init__(self) -> None:\n        self.names: list[str] = []\n\n"
        "    def append(self, name: str) -> None:\n        self.names.append(name)\n\n"
        "    def merged(self, other: 'Imports') -> 'Imports':\n        merged = Imports()\n"
        "        for name in other.names:\n            merged.append(name)\n        return merged\n"
    ),
    f"{PACKAGE}/parser/__init__.py": "",
    f"{PACKAGE}/parser/_imports_plan.py": (
        "from datamodel_code_generator.imports import Imports\n\n\n"
        "class ModuleImportLedger:\n    def append(self, imports: Imports, name: str) -> None:\n"
        "        imports.append(name)\n"
    ),
    f"{PACKAGE}/parser/_init_exports.py": (
        "from datamodel_code_generator.imports import Imports\n\n\n"
        "def build_all_exports_code(imports: Imports) -> None:\n    imports.append('re-export')\n\n\n"
        "def beside_the_writer(imports: Imports) -> None:\n    imports.append('not the writer')\n"
    ),
    f"{PACKAGE}/parser/passes.py": (
        "from typing import Any, cast\n\n"
        "from datamodel_code_generator.imports import Imports\n\n\n"
        "class ModuleContext:\n    def __init__(self) -> None:\n        self.imports = Imports()\n\n\n"
        "def direct(ctx: ModuleContext) -> None:\n    ctx.imports.append('os')\n\n\n"
        "def _add(imports: Imports) -> None:\n    imports.append('os')\n\n\n"
        "def through_a_helper(ctx: ModuleContext) -> None:\n    _add(ctx.imports)\n\n\n"
        "def through_a_cast(ctx: ModuleContext) -> None:\n    cast('Any', ctx).imports.append('os')\n\n\n"
        "def untyped(ctx: Any) -> None:\n    ctx.imports.append('os')\n"
    ),
}
"""The ledger and the imports module change an ``Imports``, and so does a writer the contract names; another def of the
writer's module, a pass directly, through a helper or a ``cast``, and a pass on an untyped value change it too."""


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_reports_imports_written_outside_the_ledger(tmp_path: Path) -> None:
    """A method that changes an ``Imports`` is called only in the ledger, the ``imports`` module and the writers.

    A call in another def, also of a writer's module, is a finding in the scope that makes it, a helper's included;
    a ``cast`` keeps the class heki knows; one on a value only ``Any`` types is not seen (a gap of heki, which a
    write-owners form would close).
    """
    _write_seeded_files(tmp_path, SEEDED_IMPORT_WRITES)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [(HAND_WRITTEN / "import_ledger.toml").read_text(encoding="utf-8")])
    result = _heki("--output-format", "json", cwd=tmp_path, config=contracts)

    found = sorted(
        (Path(item["path"]).name, item["qualname"], item["rule_code"], item["target"].rpartition(".")[2])
        for item in json.loads(result.stdout)
    )
    assert (result.returncode, found) == (
        1,
        [
            ("_init_exports.py", "beside_the_writer", "MUT204", "append"),
            ("passes.py", "_add", "MUT204", "append"),
            ("passes.py", "direct", "MUT204", "append"),
            ("passes.py", "through_a_cast", "MUT204", "append"),
        ],
    ), result.stderr


SEEDED_STORE_CALLS = {
    "pyproject.toml": SEEDED_PYPROJECT,
    f"{PACKAGE}/__init__.py": "",
    f"{PACKAGE}/parser/__init__.py": "",
    f"{PACKAGE}/parser/generation.py": (
        "class GenerationStore:\n    def __init__(self) -> None:\n        self._builder = GraphBuilder(self)\n\n"
        "    def builder(self) -> 'GraphBuilder':\n        return self._builder\n\n"
        "    def omit_field_default(self, field: object) -> None:\n        self.omitted = field\n\n\n"
        "class GraphBuilder:\n    def __init__(self, store: GenerationStore) -> None:\n        self._store = store\n\n"
        "    def omit_field_default(self, field: object) -> None:\n        self._store.omit_field_default(field)\n"
    ),
    f"{PACKAGE}/parser/passes.py": (
        "from typing import Any, cast\n\n"
        "from datamodel_code_generator.parser.generation import GenerationStore, GraphBuilder\n\n\n"
        "def through_the_builder(store: GenerationStore) -> None:\n    store.builder().omit_field_default(1)\n\n\n"
        "def direct(store: GenerationStore) -> None:\n    store.omit_field_default(1)\n\n\n"
        "def _helper(store: GenerationStore) -> None:\n    store.omit_field_default(1)\n\n\n"
        "def through_a_helper(store: GenerationStore) -> None:\n    _helper(store)\n\n\n"
        "def through_a_cast(store: GenerationStore) -> None:\n    cast('Any', store).omit_field_default(1)\n\n\n"
        "def untyped(store: Any) -> None:\n    store.omit_field_default(1)\n\n\n"
        "def own_builder(store: GenerationStore) -> GraphBuilder:\n    return GraphBuilder(store)\n"
    ),
}
"""A pass that changes the graph through the store's builder, and one that calls a store operation directly, in a
helper, through a ``cast``, on an untyped value, or that makes a builder of its own."""


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_reports_store_operations_called_outside_the_builder(tmp_path: Path) -> None:
    """A store operation is called only in the store module, and only the store module makes a ``GraphBuilder``.

    A call elsewhere, a helper's in the helper, is a finding, and so is one on a value heki cannot tie to a class.
    """
    _write_seeded_files(tmp_path, SEEDED_STORE_CALLS)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(
        contracts,
        [
            _hand_written_table("store.toml", "call-owners", "store-op"),
            _hand_written_table("store.toml", "call-owners", "graph-builder"),
        ],
    )
    result = _heki("--output-format", "json", cwd=tmp_path, config=contracts)

    found = sorted(
        (Path(item["path"]).name, item["qualname"], item["rule_code"], item["target"].rpartition(".")[2])
        for item in json.loads(result.stdout)
    )
    assert (result.returncode, found) == (
        1,
        [
            ("passes.py", "_helper", "MUT204", "omit_field_default"),
            ("passes.py", "direct", "MUT204", "omit_field_default"),
            ("passes.py", "own_builder", "MUT204", "GraphBuilder"),
            ("passes.py", "through_a_cast", "MUT204", "omit_field_default"),
            ("passes.py", "untyped", "MUT207", "omit_field_default"),
        ],
    ), result.stderr


SEEDED_PIPELINE = {
    "pyproject.toml": SEEDED_PYPROJECT,
    f"{PACKAGE}/__init__.py": "",
    f"{PACKAGE}/parser/__init__.py": "",
    f"{PACKAGE}/parser/_phases.py": "class FinalFacts:\n    pass\n",
    f"{PACKAGE}/parser/generation.py": (
        "from datamodel_code_generator.parser._phases import FinalFacts\n\n\n"
        "class GenerationStore:\n    def seal_facts(self) -> FinalFacts:\n        return FinalFacts()\n\n"
        "    def early(self) -> FinalFacts:\n        return FinalFacts()\n"
    ),
    f"{PACKAGE}/parser/base.py": (
        "class Parser:\n    def __prepare(self) -> None:\n        pass\n\n"
        "    def run(self) -> None:\n        self.__prepare()\n\n\n"
        "def outside(parser: Parser) -> None:\n    parser._Parser__prepare()\n\n\n"
        "def handed_on(parser: Parser) -> object:\n    return parser._Parser__prepare\n"
    ),
}
"""``GenerationStore.seal_facts`` builds ``FinalFacts`` and another store method does too; ``Parser`` calls its own
name-mangled method, and functions outside its body call it and read it by the mangled name."""


@needs("heki")
@pytest.mark.allow_direct_assert("the findings heki gives on a seeded package are its verdict, not a stored output")
def test_heki_reports_what_bypasses_the_pass_pipeline(tmp_path: Path) -> None:
    _write_seeded_files(tmp_path, SEEDED_PIPELINE)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [(HAND_WRITTEN / "pipeline.toml").read_text(encoding="utf-8")])
    result = _heki("--output-format", "json", cwd=tmp_path, config=contracts)

    found = sorted((Path(item["path"]).name, item["qualname"], item["rule_code"]) for item in json.loads(result.stdout))
    assert (result.returncode, found) == (
        1,
        [
            ("base.py", "handed_on", "MUT203"),
            ("base.py", "outside", "MUT204"),
            ("generation.py", "GenerationStore.early", "MUT204"),
        ],
    ), result.stderr


@needs("heki")
def test_heki_reports_a_fact_write_between_the_passes(tmp_path: Path) -> None:
    _seeded("passes", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [_hand_written_table("store.toml", "effect-boundaries", "pass-glue")])

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


PARSER_CLASS = f"{PACKAGE_NAME}.parser.base.Parser"
SEEDED_WHEN_OPTIONS = (
    f"{PARSER_CLASS}.use_annotated",
    f"{PARSER_CLASS}.run_context",
    f"{PARSER_CLASS}._run_context",
    f"{PACKAGE_NAME}.parser.base._DEFAULT_RUN_CONTEXT",
    "*.args",
    "*.config",
    "*.with_import",
    f"{PACKAGE_NAME}.parser._passes.helpers",
    f"{PACKAGE_NAME}.parser._passes._state._FLOORS",
)
"""The options of the seeded ``when`` gates: two attributes of the parser, the one of its resolver, the settings of the
run state, the module of the helpers and one context variable."""


@needs("heki")
def test_heki_reports_a_when_that_reads_what_the_run_produces(tmp_path: Path) -> None:
    """A pass's ``when`` that reads what the run produces is reported, and one that reads options is not.

    A produced fact of the parser, its resolver (as a whole too: `bool(self.model_resolver)`), the run state or a
    module is reported, and so is a read by a name the builder cannot judge (`getattr`), given by position or keyword,
    through a subscripted ``PassSpec``, in a module loop or a segment, through a helper, or in a function given by name;
    the run of a pass and the modules of a loop are no gates.
    """
    seeded = _hand_written_table(
        "pass_when.toml", "effect-boundaries", "pass-when", allow_reads=sorted(SEEDED_WHEN_OPTIONS)
    )
    state = tomllib.loads((HAND_WRITTEN / "pass_when.toml").read_text(encoding="utf-8"))["groups"]["pass-when-state"]
    group = f"[groups.pass-when-state]\nentries = {_toml_value(state['entries'])}\n"
    _seeded("when_gates", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [group, seeded])

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


@pytest.mark.allow_direct_assert("a boundary without the help of its kind must fail, not be stored as an output")
def test_each_effect_boundary_carries_the_help_its_ratchet_prints() -> None:
    contracts = [
        name
        for entry in tomllib.loads(BASELINE.read_text(encoding="utf-8"))["entries"]
        if entry["rule_code"] in check_ratchets.HEKI_OWN_KEY_RULES
        for name in entry.get("contracts", [])
    ]
    kinds = {
        check_ratchets.boundary_kind(str(boundary["name"]))
        for boundary in check_ratchets.heki_tables("effect-boundaries")
    }
    helps = {
        kind: check_ratchets.heki_messages(
            "effect-boundaries", lambda name, kind=kind: check_ratchets.boundary_kind(name) == kind
        )
        for kind in kinds
    }
    silent = [
        boundary["name"]
        for boundary in check_ratchets.heki_tables("effect-boundaries")
        if not isinstance(boundary.get("message"), str)
    ]

    assert silent == []
    assert {kind: found for kind, found in helps.items() if len(found) != 1} == {}
    assert kinds == check_ratchets.BOUNDARY_KINDS
    assert {check_ratchets.boundary_kind(name) for name in contracts} <= kinds


STORE = HAND_WRITTEN / "store.toml"
PARSER_STATE_OWNERS = frozenset({"ModuleContext", "Parser"})
"""Owners whose fact rows describe parser run state, not the model graph."""
GRAPH_ROOTS = frozenset({"DataModel", "DataModelFieldBase", "DataType", "Reference"})
"""The classes of the model graph, with every class deriving from one."""
STORE_RUN_STATE = frozenset({"ModuleContext.models", "Parser.results"})
"""The rows of the parser run state that store operations write."""


def _store_table(kind: str, name: str) -> dict[str, list]:
    """Return the contract ``name`` of ``scripts/heki_contracts/store.toml``."""
    (table,) = [table for table in tomllib.loads(STORE.read_text(encoding="utf-8"))[kind] if table["name"] == name]
    return table


def _row_attribute(repo: Repo, row: AttributeFact) -> str:
    """Return the attribute a class declares for a row: the dict of a ``name["key"]`` row, else the attribute."""
    if row.access is Access.ITEM:
        return package_classes.container(row)
    return package_classes.attribute_name(repo, row.attribute, row.access)


class _Members(TypedDict):
    """A target table that names attributes of one class."""

    classes: str
    attributes: list[str]


def _named(entries: Iterable[_Members]) -> set[tuple[str, str]]:
    """Return the class name and attribute of each member the target tables ``entries`` name."""
    return {(entry["classes"].rpartition(".")[2], attribute) for entry in entries for attribute in entry["attributes"]}


@pytest.mark.allow_direct_assert("a row the store contracts miss must fail the test, not be stored as an output")
def test_graph_writes_hold_every_fact_row() -> None:
    """``graph-writes`` of store.toml guards each fact, presentation and cache row, by its class or by name.

    The classes it takes whole hold every row but those of the parser run state, of which it names the ones store
    operations write. What its ``exclude`` leaves out, by a group or by name, is a cached property the contract names,
    a name of ``graph-class-names``, or has a bookkeeping row, and no fact has an attribute of that name.
    ``graph-getters`` takes the same classes whole.
    """
    repo = default_repo()
    classes = package_classes.Classes(repo)
    groups = tomllib.loads(STORE.read_text(encoding="utf-8"))["groups"]
    whole, named, *run_state = _store_table("write-owners", "graph-writes")["targets"]
    roots = whole["classes"]["subclasses-of"]
    taken = {name.rpartition(".")[2] for name in classes.bases if not {*roots}.isdisjoint(classes.lineage(name))}
    rows = {
        (row.owner, package_classes.attribute_name(repo, row.attribute, row.access)): row
        for row in ATTRIBUTE_FACTS
        if row.owner not in PARSER_STATE_OWNERS
    }
    excluded = [groups[entry[1:]] if isinstance(entry, str) else [entry] for entry in whole["exclude"]]
    cached = {name for name, row in rows.items() if row.access is Access.CACHED_PROPERTY}
    left_out = {name for entries in excluded for name in _named(entries)} - cached
    bookkeeping = {name for name, row in rows.items() if row.kind is FactKind.BOOKKEEPING}

    assert sorted({owner for owner, _ in rows} - taken) == []
    assert {".".join(target.split(".")[-2:]) for target in run_state} == STORE_RUN_STATE
    assert (whole["attributes"], named, _named(groups["graph-cached-properties"])) == (
        "*",
        "@graph-cached-properties",
        cached,
    )
    assert left_out - bookkeeping == _named(groups["graph-class-names"])
    assert {name for _, name in left_out} & {name for _, name in rows.keys() - bookkeeping} == set()
    assert [_store_table("write-owners", name)["targets"] for name in ("graph-class-names", "graph-getters")] == [
        ["@graph-class-names"],
        [{**whole, "exclude": ["@graph-cached-properties"]}],
    ]


@needs("heki")
@pytest.mark.allow_direct_assert("a name no store hook writes must fail the test, not be stored as an output")
def test_hook_writes_names_what_the_store_hooks_write() -> None:
    """The hooks write each name directly, and ``Reference.children`` through ``_graph_links.py``."""
    hooks = tomllib.loads(STORE.read_text(encoding="utf-8"))["groups"]["store-hooks"]
    writes = [write for scope in _inspect(ROOT) if scope["fqn"] in hooks for write in scope["writes"]["attrs"]]
    ((target,), written) = _store_table("write-owners", "hook-writes")["targets"], {"children"}
    written |= {write["attr"] for write in writes if write["direct"]}
    assert target["exclude"][0]["attributes"] == sorted(written)


DECISIONS = HAND_WRITTEN / "decisions.toml"


@pytest.mark.allow_direct_assert("a render fact the decision contracts miss must fail the test, not be stored")
def test_render_facts_name_the_render_rows_of_the_fact_tables() -> None:
    """``render-facts`` of decisions.toml names each row of a graph class that holds no fact final at B1.

    A row of one entry of a dict attribute names the attribute, as heki reads an entry as the whole attribute; the
    rows of the parser's run state are not the graph's.
    """
    repo = default_repo()
    rows = {
        f"{row.owner}.{name}"
        for row in ATTRIBUTE_FACTS
        if holds_render_facts(row) and row.owner not in PARSER_STATE_OWNERS
        for name in [_row_attribute(repo, row)]
    }
    named = set(tomllib.loads(DECISIONS.read_text(encoding="utf-8"))["groups"]["render-facts"]["entries"])

    assert (sorted(rows - named), sorted(named - rows)) == ([], []), (
        "name the row in render-facts of scripts/heki_contracts/decisions.toml, or drop the name no row holds"
    )


@pytest.mark.allow_direct_assert("a held parse method the contracts miss must fail the test, not be stored as output")
def test_the_held_parse_methods_are_the_entries_of_the_tables() -> None:
    """``held:parse-methods`` of decisions.toml names the parse methods the entries of its dispatch tables hold.

    Each is named with the same member of every Protocol of the package that declares it, as heki judges a use through
    a value typed with a Protocol by the Protocol's declaration. A mark that binds a parameter to a constant is a
    project test (`test_keyword_marks_are_made_only_by_their_builders`).
    """
    repo = default_repo()
    protocols = package_classes.Protocols(repo)
    document = tomllib.loads(DECISIONS.read_text(encoding="utf-8"))
    named = sorted(
        target for table in document["call-owners"] if table["name"].startswith("held:") for target in table["targets"]
    )
    held = [f"{package_classes.module_name(h.path)}.{h.name}" for h in held_parse_methods(repo)]

    assert named == sorted({target for name in held for target in protocols.targets(name)})


@pytest.mark.allow_direct_assert("a fact write the glue contract misses must fail the test, not be stored")
def test_pass_glue_forbids_the_writes_of_the_fact_rows() -> None:
    """``pass-glue`` of store.toml forbids every fact row's write.

    A fact row of a class outside the graph classes it names (``Class.*``) is named itself. The hooks of the pipeline
    tables are its scopes by what a ``HookCall`` runs (``passed-to``), and heki follows their calls into the parser.
    """
    glue = _store_table("effect-boundaries", "pass-glue")
    classes = package_classes.Classes(default_repo())
    forbidden = set(glue["forbid-writes"])
    graph = {name.removesuffix(".*") for name in forbidden if name.endswith(".*")}
    outside = {
        f"{row.owner}.{row.attribute}"
        for row in ATTRIBUTE_FACTS
        if row.kind is FactKind.FACT
        and row.access is not Access.CACHED_PROPERTY
        and not any(
            base.rpartition(".")[2] in graph
            for name in classes.bases
            if name.rpartition(".")[2] == row.owner
            for base in classes.lineage(name)
        )
    }

    assert sorted(outside - forbidden) == []


STORE_MODULE = f"{PACKAGE_NAME}.parser.generation"

DEEP_WARNING_MODULES = (f"{PACKAGE_NAME}.parser", f"{PACKAGE_NAME}.model", f"{PACKAGE_NAME}.types")
"""The packages and modules whose warnings name their caller's frame (``stacklevel=2``)."""
CALLER_STACKLEVEL = 2
"""The ``stacklevel`` that names the caller of the function that warns."""
DEEP_WARNINGS = {
    f"{PACKAGE_NAME}.model.pydantic_v2.base_model._LegacyPydanticExtraTemplate._warn_template_update": (
        "the caller of render() (L7)"
    ),
    f"{PACKAGE_NAME}.parser._intersection.warn_unsatisfiable": (
        "the parser method that met the unsatisfiable schema (L1)"
    ),
    f"{PACKAGE_NAME}.parser._intersection.warn_untaken_patterns": "the parser method that conjoined the patterns (L1)",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._build_allof_type": (
        "the parser method that built the allOf (L1)"
    ),
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._check_array_version_features": (
        "the parser method that checked the array (L1)"
    ),
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._check_version_specific_features": (
        "the parser method that checked the schema (L1)"
    ),
    f"{PACKAGE_NAME}.parser.protobuf._ProtobufDescriptorConverter._effective_version": (
        "the parser method that read the syntax (L1)"
    ),
    f"{PACKAGE_NAME}.parser._passes._warnings.warn_as_module": "the frame its caller's stacklevel names",
    f"{PACKAGE_NAME}.parser._passes._warnings.warn_as_parser_base": "the frame its caller's stacklevel names",
    f"{PACKAGE_NAME}.parser._pipeline.warn_at_parse_caller": "the outermost frame, outside Parser.parse()",
}
"""The functions of `DEEP_WARNING_MODULES` that warn for a frame above their caller, each with the frame it names.

The ratchet counts the entries (``allowlist:DEEP_WARNINGS``), so the table only shrinks."""
BUILDER_MARK_SITES = (
    f"{PACKAGE_NAME}.parser._object_maps._with_null",
    f"{PACKAGE_NAME}.parser._object_maps.get_additional_properties_root_field",
    f"{PACKAGE_NAME}.parser._object_maps.get_typed_additional_properties_field",
    f"{PACKAGE_NAME}.parser._type_overrides._spelled_types",
    f"{PACKAGE_NAME}.parser._value_keywords.get_data_type_from_json_value",
    f"{PACKAGE_NAME}.parser.graphql.GraphQLParser._graphql_data_type",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._build_allof_type",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._build_allof_type",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._build_lightweight_type",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser._build_lightweight_type",
    f"{PACKAGE_NAME}.parser.jsonschema.JsonSchemaParser.parse_array_fields",
)
"""The calls with a builder's keyword mark, made or handed on in a dict, that its builder and parts do not make.

The ratchet counts the entries (``allowlist:BUILDER_MARK_SITES``), so the table only shrinks."""
TYPED_DICT_CONSTRUCTS = "python.typed_dict_*"
"""The constructs of the target Python version that parser code asks no requirement reader about."""
REQUIREMENT_READERS = (
    f"{PACKAGE_NAME}._requirements.python_target_meets",
    f"{PACKAGE_NAME}._format_types.PythonVersion._meets",
)
"""The functions that answer whether the target Python has a construct (``construct`` is their parameter)."""
INITIALIZERS = frozenset({"__init__", "__post_init__", "model_post_init", "__setstate__"})
"""The methods that initialize an object of their class, whose writes on it are no writes of the graph."""
HOST_SUFFIX = "Host"
"""The suffix of the Protocols through which a concern module may reach a private member (``allowed-protocols``)."""


@functools.cache
def _inspect(root: Path) -> tuple[dict[str, object], ...]:
    """Return the facts of every scope of the package under ``root``, as ``heki inspect --project src`` writes them."""
    result = subprocess.run(
        [shutil.which("heki", path=sysconfig.get_path("scripts")) or "heki", "inspect", "--project", "src"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    return tuple(json.loads(line) for line in result.stdout.splitlines())


@functools.cache
def _callees(root: Path) -> dict[tuple[str, int, int], frozenset[str]]:
    """Return what heki resolves each call of the package to, by path, line and 0-based column of the call."""
    found: dict[tuple[str, int, int], set[str]] = {}
    for scope in _inspect(root):
        for call in scope["calls"]:
            at = call["at"]
            found.setdefault((scope["path"], at["line"], at["column"] - 1), set()).add(call["callee"])
    return {place: frozenset(callees) for place, callees in found.items()}


def _modules(prefixes: tuple[str, ...]) -> Iterator[tuple[str, str, SourceModule]]:
    """Yield the path, the dotted name and the source model of each module of the package at or below a prefix."""
    repo = default_repo()
    for rel, module in sorted(package_classes.package_modules(repo).items()):
        if any(module == prefix or module.startswith(f"{prefix}.") for prefix in prefixes):
            yield rel, module, repo.model(rel)


def _caller(module: str, model: SourceModule, node: ast.AST) -> str:
    """Return the function, class or module body that makes a call: a comprehension is part of the code around it."""
    scope = model.scope_of(node)
    while scope.kind == "comprehension" and scope.parent is not None:
        scope = scope.parent
    return f"{module}.{scope.qualname}"


def model_calls(model: SourceModule) -> Iterator[tuple[ast.Call, frozenset[str]]]:
    """Yield every call of a module with the origin of the name it calls, where the source model reads one."""
    for node in ast.walk(model.tree):
        if isinstance(node, ast.Call):
            origin = model.origin(node.func)
            yield node, frozenset({origin} if origin else ())


def _calls(rel: str, model: SourceModule) -> list[tuple[ast.Call, frozenset[str]]]:
    """Return every call of a module with what it calls: what heki resolves it to, and the origin of its name."""
    callees = _callees(ROOT)
    return [
        (node, callees.get((rel, node.lineno, node.col_offset), frozenset()) | named)
        for node, named in model_calls(model)
    ]


def _within(caller: str, scopes: list[str]) -> bool:
    """Return whether a caller is one of ``scopes`` or nested in one."""
    return any(caller == scope or caller.startswith(f"{scope}.") for scope in scopes)


@functools.cache
def _parameter_position(callee: str, parameter: str) -> int | None:
    """Return the position a call of ``callee`` binds ``parameter`` by, its receiver left out for a method.

    None where the callee has no such parameter or no signature Python can read: a builtin without one, or a name whose
    lookup warns (``pytest.mark.<name>`` makes a mark of any name).
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            target = pkgutil.resolve_name(callee)
        names = list(inspect.signature(target).parameters)
    except (ImportError, AttributeError, TypeError, ValueError, Warning):
        return None
    if parameter not in names:
        return None
    method = not isinstance(target, type) and "." in getattr(target, "__qualname__", "") and names[0] == "self"
    return names.index(parameter) - method


def _bound(call: ast.Call, parameter: str, callees: Iterable[str]) -> ast.expr | None:
    """Return the value a call binds to a parameter: by keyword, in a ``**`` dict display or by position.

    A position counts where one of the callees has the parameter there.
    """
    for keyword in call.keywords:
        if keyword.arg == parameter:
            return keyword.value
        if keyword.arg is None and isinstance(keyword.value, ast.Dict):
            for key, value in zip(keyword.value.keys, keyword.value.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == parameter:
                    return value
    positional = [arg for arg in call.args if not isinstance(arg, ast.Starred)]
    for callee in sorted(callees):
        position = _parameter_position(callee, parameter)
        if position is not None and len(positional) > position:
            return positional[position]
    return None


def _constant(node: ast.expr | None) -> object:
    """Return the value of a constant expression, else a value no mark takes."""
    return node.value if isinstance(node, ast.Constant) else NotImplemented


@functools.cache
def _package_classes() -> package_classes.Classes:
    """Return the classes of the package with their bases read by origin."""
    return package_classes.Classes(default_repo())


def _names(call: ast.Call, callees: frozenset[str], callee: str) -> bool:
    """Return whether a call may call ``callee``: a class or a subclass through its own methods, or by member name.

    A method also stands for that member of each Protocol of the package that declares it, so any receiver counts.
    """
    classes = _package_classes()
    return getattr(call.func, "attr", None) == callee.rpartition(".")[2] or any(
        name == callee or name.startswith(f"{callee}.") or classes.derives(name.rpartition(".")[0], callee)
        for name in callees
    )


@needs("heki")
@pytest.mark.allow_direct_assert("a deep warning the table does not list must fail, not be stored as an output")
def test_deep_warnings_name_the_frame_the_table_lists() -> None:
    """A warning of the parser, model and type modules names its caller's frame (``stacklevel=2``).

    A call that binds a ``stacklevel`` (by keyword, or by position where heki or the import names the callee) to
    anything but an integer of at most 2 is made only in a function of `DEEP_WARNINGS`, which says the frame it names,
    and every function listed there makes one, so the list holds no stale entry.
    """
    deep = {
        caller
        for rel, module, model in _modules(DEEP_WARNING_MODULES)
        for _, caller in deep_warnings(module, model, _calls(rel, model))
    }

    assert sorted(deep - set(DEEP_WARNINGS)) == [], "list the frame each of these warnings names in DEEP_WARNINGS"
    assert sorted(set(DEEP_WARNINGS) - deep) == [], "these functions of DEEP_WARNINGS make no deep warning"


def deep_warnings(
    module: str, model: SourceModule, calls: Iterable[tuple[ast.Call, frozenset[str]]]
) -> Iterator[tuple[ast.Call, str]]:
    """Yield each call that binds a ``stacklevel`` other than an integer of at most 2, with its caller."""
    for call, callees in calls:
        level = _bound(call, "stacklevel", callees)
        value = _constant(level)
        if level is not None and not (type(value) is int and value <= CALLER_STACKLEVEL):
            yield call, _caller(module, model, call)


def keyword_marks(
    mark: Mark, module: str, model: SourceModule, calls: Iterable[tuple[ast.Call, frozenset[str]]]
) -> Iterator[tuple[ast.Call, str]]:
    """Yield each call that makes a builder's keyword mark, with its caller."""
    for call, callees in calls:
        if _names(call, callees, mark.callee) and _constant(_bound(call, mark.keyword, [mark.callee])) == mark.value:
            yield call, _caller(module, model, call)


def _names_expression(model: SourceModule, expression: ast.expr, callee: str) -> bool:
    """Return whether an expression names ``callee``: by its last name, or by the origin the source model reads."""
    last = getattr(expression, "attr", getattr(expression, "id", None))
    return last == callee.rpartition(".")[2] or model.origin(expression) == callee


def handed_on_flags(
    mark: Mark, module: str, model: SourceModule, calls: Iterable[tuple[ast.Call, frozenset[str]]]
) -> Iterator[tuple[ast.Call, str]]:
    """Yield each call that may hand a builder's keyword mark on, in a dict or through ``functools.partial``.

    Each comes with its caller.

    The call records of heki hold no argument values, so these two shapes are read from the module itself: a call of
    the mark's callee that passes ``**`` (the dict may hold the flag), and a ``functools.partial`` of the callee that
    binds the flag to the mark's value or passes ``**``.
    """
    for call, callees in calls:
        spread = any(keyword.arg is None for keyword in call.keywords)
        if _names(call, callees, mark.callee):
            handed = spread
        elif "functools.partial" in callees and call.args and _names_expression(model, call.args[0], mark.callee):
            handed = spread or any(
                keyword.arg == mark.keyword and _constant(keyword.value) == mark.value for keyword in call.keywords
            )
        else:
            continue
        if handed:
            yield call, _caller(module, model, call)


BACKEND_MODULES = [
    pattern.removesuffix(".*")
    for pattern in tomllib.loads((HAND_WRITTEN / "layers.toml").read_text(encoding="utf-8"))["groups"][
        "backend-modules"
    ]
]
"""The modules of the concrete output backends, as ``layers.toml`` names them."""


def backend_names(
    module: str, model: SourceModule, calls: Iterable[tuple[ast.Call, frozenset[str]]]
) -> Iterator[tuple[ast.Call, str, str]]:
    """Yield each call that names a concrete backend by ``module`` or asks for a TypedDict construct.

    Each comes with its caller and the argument: ``module='<backend module>'`` or ``construct='<construct>'``.
    """
    for call, callees in calls:
        named = _constant(_bound(call, "module", callees))
        if isinstance(named, str) and any(named == b or named.startswith(f"{b}.") for b in BACKEND_MODULES):
            yield call, _caller(module, model, call), f"module={named!r}"
        for reader in (reader for reader in REQUIREMENT_READERS if _names(call, callees, reader)):
            construct = _constant(_bound(call, "construct", [reader]))
            if isinstance(construct, str) and fnmatchcase(construct, TYPED_DICT_CONSTRUCTS):
                yield call, _caller(module, model, call), f"construct={construct!r}"


@needs("heki")
@pytest.mark.allow_direct_assert("a bypass of a builder must fail the test, not be stored as an expected output")
def test_keyword_marks_are_made_only_by_their_builders() -> None:
    """A call with a builder record's keyword mark is made under its ``within`` directory only by the builder and parts.

    heki's call-owners contracts hold the marks without a keyword; a mark that binds a parameter to a constant
    (``DataType(is_dict=True)``) is checked here, by keyword, by position or in a ``**`` dict display, on a callee heki
    resolves (``parser.data_type(...)`` makes a ``DataType``) or a receiver of any class for a method. A flag handed
    on (a call of the callee with ``**``, or a ``functools.partial`` of it that binds the flag or passes ``**``) is
    read by `handed_on_flags`. `BUILDER_MARK_SITES` holds today's other callers.
    """
    found: Counter[str] = Counter()
    for record in (record for record in BUILDER_HOMES if record.within):
        allowed = [f"{package_classes.module_name(home.path)}.{home.name}" for home in (record.builder, *record.parts)]
        prefix = package_classes.module_name(f"{record.within}__init__.py")
        for mark in record.marks:
            for rel, module, model in _modules((prefix,)):
                calls = _calls(rel, model)
                made = {
                    id(call): caller
                    for call, caller in (
                        *keyword_marks(mark, module, model, calls),
                        *handed_on_flags(mark, module, model, calls),
                    )
                }
                found.update(caller for caller in made.values() if not _within(caller, allowed))

    assert found == Counter(BUILDER_MARK_SITES), "build the output through its builder (scripts/decision_homes.py)"


@needs("heki")
@pytest.mark.allow_direct_assert("a backend named in parser code must fail the test, not be stored as an output")
def test_parser_code_names_no_backend_module_and_asks_no_typed_dict_construct() -> None:
    """Parser code names no output backend by a ``module=`` argument, and asks the target for no TypedDict construct.

    A ``module`` string naming a concrete backend (``backend-modules`` of ``layers.toml``) or a module below one, bound
    by keyword, in a ``**`` dict display or by position where the callee has the parameter, and a call of a
    requirement reader with a ``construct`` of `TYPED_DICT_CONSTRUCTS`, are findings in every module of the parser
    layers (``parser`` and ``parser-passes``, as heki's contract named them): the backend declares a neutral capability
    instead.
    """
    layers = package_classes.import_layers(default_repo())
    parsers = tuple(sorted([*layers["parser"], *layers["parser-passes"]]))
    found = [
        (caller, argument)
        for rel, module, model in _modules(parsers)
        if module in parsers
        for _, caller, argument in backend_names(module, model, _calls(rel, model))
    ]

    assert found == [], "parser code must query a neutral capability, not a backend or a TypedDict construct"


@needs("heki")
@pytest.mark.allow_direct_assert("a key without a row must fail the test, not be stored as an expected output")
def test_every_dict_key_the_package_writes_on_a_row_owner_has_a_row() -> None:
    """A row names each ``__dict__`` key the package writes on an object of a class with rows.

    ``graph-writes`` of ``store.toml`` reports such a key on the graph, but heki 0.42 has no target for a key without
    the attribute of that name: the keys of the parser run state, and those in a function a contract lets write the
    attribute, are held here. The store module may write any key, and one of `INITIALIZERS` any of its own object.
    """
    repo = default_repo()
    classes = package_classes.Classes(repo)
    rows = {(row.owner, package_classes.attribute_name(repo, row.attribute, row.access)) for row in ATTRIBUTE_FACTS}
    groups = tomllib.loads(STORE.read_text(encoding="utf-8"))["groups"]
    class_names = {name for _, name in _named(groups["graph-class-names"])}
    found = []
    for scope in _inspect(ROOT):
        if scope["module"] == STORE_MODULE:
            continue
        holder, _, method = scope["fqn"].rpartition(".")
        for write in scope["writes"]["attrs"]:
            if not write["direct"] or write["kind"] != "dict_direct":
                continue
            owners = {name.rpartition(".")[2] for name in classes.lineage(write["class"]) if name in classes.bases}
            named = {attribute for owner, attribute in rows if owner in owners}
            initializes = method in INITIALIZERS and classes.derives(holder, write["class"])
            unnamed = {write["attr"]} - named if named and not initializes else ()
            found += [f"{scope['fqn']} writes {write['class']}.__dict__[{attribute!r}]" for attribute in unnamed]
        found += [
            f"{scope['fqn']} writes {access['name']} on an object of unknown class"
            for access in scope["unresolved"]
            if access["access"] == "write" and access["name"] in class_names
        ]

    assert found == [], "add a row for the key to scripts/fact_tables.py"


def inherited_rows(root: Path, rows: Iterable[AttributeFact]) -> list[str]:
    """Return the rows, as ``<owner>.<attribute>``, that name an attribute no class of the owner's name declares.

    A class of the owner's name or one deriving from it declares the attribute.

    A class declares what its body binds or annotates and what the code writes on a value of the class (``self.x =
    ...``, a ``__dict__`` item, as ``heki inspect --project`` lists the writes); a ``__dict__`` key written on a value
    of unknown class is declared by no class, and a row names it. A row whose classes of its owner's name
    declare nothing of the name names the attribute of a base class, or nothing at all, which no contract tells:
    ``graph-writes`` of ``store.toml`` takes whole classes.
    """
    repo = Repo(root, Page([], [], [], []))
    classes = package_classes.Classes(repo)
    declared = {name: set(scope.bindings) for name, (_, scope) in classes._scopes.items()}
    keys: set[str] = set()
    for scope in _inspect(root):
        for write in scope["writes"]["attrs"]:
            if write["direct"] and write["kind"] in {"direct_attr", "set_attr", "dict_direct"}:
                declared.setdefault(write["class"], set()).add(write["attr"])
        lines = Path(root, scope["path"]).read_text(encoding="utf-8").splitlines()
        keys.update(
            access["name"]
            for access in scope["unresolved"]
            if access["access"] == "write" and "__dict__[" in lines[access["at"]["line"] - 1]
        )
    by_name: dict[str, list[str]] = {}
    for name in classes.bases:
        by_name.setdefault(name.rpartition(".")[2], []).append(name)
    found = []
    for row in rows:
        attribute = _row_attribute(repo, row)
        holders = [
            name for name in classes.bases if any(classes.derives(name, owner) for owner in by_name.get(row.owner, []))
        ]
        if attribute not in keys and not any(attribute in declared.get(holder, ()) for holder in holders):
            found.append(f"{row.owner}.{row.attribute}")
    return found


@needs("heki")
@pytest.mark.allow_direct_assert("a row on a class that does not declare its attribute must fail, not be stored")
def test_each_row_names_the_class_that_declares_its_attribute() -> None:
    assert inherited_rows(ROOT, ATTRIBUTE_FACTS) == [], (
        "name the class that declares the attribute in its row of scripts/fact_tables.py"
    )


@needs("heki")
def test_the_inherited_row_check_finds_the_row_of_the_seeded_package(tmp_path: Path) -> None:
    """`inherited_rows` finds the rows of the seeded package ``keys`` whose attribute their class does not declare.

    ``Enum.fields`` is a base class's attribute; the others (a key no code writes, a cached property, an attribute no
    class has) name nothing.
    """
    _seeded("keys", tmp_path)

    assert_output("".join(f"{row}\n" for row in inherited_rows(tmp_path, SEEDED_KEY_ROWS)))


def attributes_without_row(root: Path, rows: Iterable[AttributeFact]) -> list[str]:
    """Return the attributes, as ``<class>.<attribute>``, that a class of the model graph has and no row names.

    A class has the attributes its body annotates, but class variables, those its methods set on their receiver and
    those any code sets on a value of it, as ``heki inspect --project`` lists the writes. The row may name any class it
    derives from. The members ``graph-class-names`` of ``store.toml`` names need none.
    """
    repo = Repo(root, Page([], [], [], []))
    classes = package_classes.Classes(repo)
    named = {(row.owner, _row_attribute(repo, row)) for row in rows}
    named |= _named(tomllib.loads(STORE.read_text(encoding="utf-8"))["groups"]["graph-class-names"])
    found = {
        (name, binding.mangled)
        for name, (model, scope) in classes._scopes.items()
        for hint in model.annotations
        if hint.target is not None
        and (binding := model.binding_at(hint.target)) is not None
        and binding.scope is scope
        and "ClassVar" not in {ast.unparse(item).rpartition(".")[2] for item in model.type_expressions(hint.node)}
    }
    found |= {
        (name, attribute)
        for name, (model, scope) in classes._scopes.items()
        for attribute in model.class_members(scope).keys() - scope.bindings.keys()
    }
    found |= {
        (write["class"], write["attr"])
        for scope in _inspect(root)
        for write in scope["writes"]["attrs"]
        if write["direct"] and write["kind"] in {"direct_attr", "set_attr"}
    }
    owners = {name: {base.rpartition(".")[2] for base in classes.lineage(name)} for name in classes.bases}
    return sorted(
        f"{name.rpartition('.')[2]}.{attribute}"
        for name, attribute in found
        if owners.get(name, set()) & GRAPH_ROOTS and not {(owner, attribute) for owner in owners[name]} & named
    )


@needs("heki")
def test_the_missing_row_check_finds_the_attributes_of_the_seeded_package(tmp_path: Path) -> None:
    """`attributes_without_row` finds each way the seeded package ``attributes`` gives a graph class an attribute.

    ``covered`` has a row for one of its entries; ``key`` is a ``__dict__`` key, which ``graph-writes`` judges.
    """
    row = AttributeFact("DataModel", 'covered["key"]', FactKind.FACT, (Fact.FIELD_TYPES,), access=Access.ITEM)
    _seeded("attributes", tmp_path)

    assert_output("".join(f"{attribute}\n" for attribute in attributes_without_row(tmp_path, [row])))


@needs("heki")
@pytest.mark.allow_direct_assert("an attribute without a row must fail the test, not be stored as an expected output")
def test_each_attribute_of_the_model_graph_has_a_row() -> None:
    """The finality check of the test suite watches only the attributes the rows name."""
    assert attributes_without_row(ROOT, ATTRIBUTE_FACTS) == [], "add its row to scripts/fact_tables.py"


@pytest.mark.allow_direct_assert("a second row of one attribute must fail the test, not be stored as an output")
def test_each_attribute_has_one_row() -> None:
    rows = Counter((row.owner, row.attribute) for row in ATTRIBUTE_FACTS)
    assert [name for name, count in rows.items() if count > 1] == [], "leave one row in scripts/fact_tables.py"


def _refusal(build: Callable[[], object]) -> str:
    """Return the message of the error a build raises, or say it built."""
    try:
        build()
    except ValueError as error:
        return str(error)
    return "built"


def test_attribute_fact_rows_refuse_contradictions() -> None:
    row = functools.partial(AttributeFact, "DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES,))
    builds = {
        "bookkeeping-facts": functools.partial(
            AttributeFact, "DataType", "parent", FactKind.BOOKKEEPING, (Fact.FIELD_TYPES,)
        ),
        "fact-without-fact": functools.partial(AttributeFact, "DataType", "type", FactKind.FACT, (RenderFact.QUOTING,)),
        "fact-without-facts": functools.partial(AttributeFact, "DataType", "type", FactKind.FACT, ()),
        "presentation-with-fact": functools.partial(
            AttributeFact, "DataType", "alias", FactKind.PRESENTATION, (Fact.FIELD_TYPES,)
        ),
        "cache-with-fact": functools.partial(AttributeFact, "DataType", "_MEMO", FactKind.CACHE, (Fact.FIELD_TYPES,)),
        "item-without-key": functools.partial(row, access=Access.ITEM),
        "key-without-item": functools.partial(
            AttributeFact, "DataType", 'extras["k"]', FactKind.FACT, (Fact.FIELD_TYPES,)
        ),
        "plan-row": functools.partial(AttributeFact, "Parser", "_plans", FactKind.FACT, (RenderFact.PLANS,)),
        "rendered-nullability-fact": functools.partial(
            AttributeFact, "DataType", "is_optional", FactKind.FACT, (Fact.NULLABLE,)
        ),
        "rendered-nullability-presentation": functools.partial(
            AttributeFact, "DataType", "_NULL", FactKind.PRESENTATION, (Fact.NULLABLE,)
        ),
        "cache-of-render-facts": functools.partial(
            AttributeFact, "DataModel", "_PLAN", FactKind.CACHE, (RenderFact.QUOTING,)
        ),
        "item": functools.partial(
            AttributeFact,
            "DataType",
            'extras["k"]',
            FactKind.FACT,
            (Fact.FIELD_TYPES,),
            access=Access.ITEM,
        ),
    }

    assert_output("".join(f"{name}: {_refusal(build)}\n" for name, build in builds.items()))


@pytest.mark.allow_direct_assert("a class deriving from a Host must fail the test, not be stored as an output")
def test_every_class_deriving_from_a_host_is_a_host() -> None:
    """A class of the package that derives from a ``*Host`` class is named ``*Host`` itself.

    The host contracts let a concern module reach a private member through a value typed with a ``*Host`` Protocol
    (``allowed-protocols``), and heki takes in every class deriving from one; so a subprotocol or an implementation
    named otherwise would open the members of the classes it derives from.
    """
    classes = package_classes.Classes(default_repo())
    found = sorted(
        name
        for name in classes.bases
        if not name.endswith(HOST_SUFFIX) and any(base.endswith(HOST_SUFFIX) for base in classes.lineage(name)[1:])
    )

    assert found == [], "name the class *Host, or reach the members through a Host the concern module declares"
