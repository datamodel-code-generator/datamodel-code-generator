"""Tests for heki's contracts of the package: written from the records, and held against today's findings.

heki is a development dependency: the ``heki`` dependency group, which ``dev`` includes and of CI only the ``heki`` tox
environment installs, so the tests that run it need the ``heki`` capability. ``scripts/heki.toml`` is written by hand
and includes the contracts written by hand (``scripts/heki_contracts/store.toml`` holds the generation store's) and
``scripts/heki_contracts/generated.toml``, which ``scripts/build_heki_contracts.py`` writes;
``scripts/heki_baseline.toml`` records today's findings, which only shrink (``scripts/check_ratchets.py`` counts their
sites).

The project checks at the end hold what heki's contracts held until heki 0.29.0, which has no key for them: a call
target with an argument list (``stacklevel``, a builder's keyword mark, a ``module=`` or ``construct=`` argument),
``forbid-cached-property-on``, ``unlisted-dict-keys``, ``inherited-contract-entries`` and ``protocol-subclasses``.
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
import sys
import sysconfig
import warnings
from collections import Counter
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import tomllib

from scripts import build_heki_contracts, check_ratchets
from scripts._decision_home_reads import default_repo, held_parse_methods
from scripts._package_layers import CONCRETE_BACKEND_ROOTS
from scripts.check_generation_store_usage import PARSER_STATE_OWNERS
from scripts.decision_homes import BUILDER_HOMES, Mark
from scripts.fact_tables import (
    ATTRIBUTE_FACTS,
    Access,
    AttributeFact,
    Fact,
    FactKind,
    Phase,
    RenderFact,
    holds_render_facts,
)
from tests.capabilities import needs
from tests.conftest import assert_output
from tests.test_check_ratchets_script import _repository, _stable

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from scripts._source_model import Scope as ModelScope
    from scripts._source_model import SourceModule

pytestmark = pytest.mark.xdist_group("where-repo")
"""`scripts/where.py` parses the package and the scripts once per process (`Repo`)."""
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_heki_contracts.py"
CONTRACTS = ROOT / "scripts" / "heki.toml"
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

    With ``unmatched``, an entry that names nothing is what scripts/heki.toml makes it too.
    """
    settings = tomllib.loads(MAIN)["lint"]
    lint = ["[lint]", *(f"{key} = {json.dumps(settings[key])}" for key in ENTRY_SETTINGS), ""] if unmatched else []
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


def _heki(*args: str, cwd: Path, config: Path = CONTRACTS) -> subprocess.CompletedProcess[str]:
    """Run heki of the environment (the heki dependency group installs it), with the contracts of the repository."""
    heki = shutil.which("heki", path=sysconfig.get_path("scripts")) or "heki"
    command = [heki, "check", "--config", str(config), *args, "src"]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


@pytest.mark.allow_direct_assert("the contracts out of date must fail the test, not be stored as an expected output")
def test_heki_contracts_are_written_from_the_records() -> None:
    """scripts/heki.toml is what scripts/build_heki_contracts.py writes from today's records."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"], cwd=ROOT, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.allow_direct_assert("an older heki must stop with a clear error, not be stored as an expected output")
def test_the_contracts_require_the_pinned_heki() -> None:
    """``required-version`` of scripts/heki.toml is at least the heki that the ``heki`` dependency group pins."""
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
    """No import cycle of the package runs while its modules load: at module or class level, under a guard too."""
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
            item["target"],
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
    """The contracts of the repository report what the docstrings of each seeded package say, and nothing else."""
    _seeded(case, tmp_path)

    result = _heki(
        "--baseline", BASELINE.name, "--output-format", "json", cwd=tmp_path, config=_seeded_contracts(tmp_path)
    )

    assert_output(_reports(result))


@needs("heki")
def test_the_module_level_guard_reports_only_the_cycle_that_runs_while_its_modules_load(tmp_path: Path) -> None:
    """The guard of the imports that run while their modules load reports the module-level cycle of the seeded ones."""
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

    The import boundaries and the architecture contracts come from the layers of `_package_layers.classify_source_path`.
    A read of a member only a backend reads, a backend named by module, an output family selected, a module of
    ``sys.modules`` read by shared model code and a private member of a parser reached from the entry point are
    findings, through ``getattr`` and ``hasattr`` too, and on a value heki cannot tie to a class by name. An import
    counts in a function, under ``TYPE_CHECKING``, guarded and by name (``importlib.import_module`` with a constant,
    an alias, a relative name and its package, ``__import__``); a by-name import of a name the code does not fix is
    ``IMP202``. The ``allowed.py`` fixtures and the composition root give none; a name bound to ``importlib`` on one
    branch and to another module on the other is no import heki can name.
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
    ``MUT204``, in a module of only a body too; ``__main__`` and the root's own re-exports give none.
    """
    places = {
        f"root_import/datamodel_code_generator/{fixture}": place for fixture, place in ROOT_IMPORT_FIXTURES.items()
    }
    found = _layer_import_reports(tmp_path, (), places)

    assert_output(found)


def test_the_import_boundaries_raise_where_the_layer_table_is_out_of_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A layer the check does not classify, or a rule no module of the package is subject to, is an error."""
    (tmp_path / PACKAGE).mkdir(parents=True)
    (tmp_path / PACKAGE / "__init__.py").write_text("", encoding="utf-8")
    repo = build_heki_contracts.Repo(tmp_path, build_heki_contracts.Page([], [], [], []))

    with pytest.raises(
        ValueError, match=r"^import boundaries without a module of the package to judge: root-import, facts-import,"
    ):
        build_heki_contracts.import_boundary_contracts(repo)
    build_heki_contracts.import_boundary_contracts(repo, partial=True)
    with pytest.raises(ValueError, match=r"^architecture contracts without a module of the package to judge: "):
        build_heki_contracts.architecture_contracts(repo)
    build_heki_contracts.architecture_contracts(repo, partial=True)
    monkeypatch.setitem(build_heki_contracts._LEAF_IMPORTS, "no-such-layer", ((), "why"))
    with pytest.raises(ValueError, match=r"classify: no-such-layer$"):
        build_heki_contracts.import_boundary_contracts(repo, partial=True)


@pytest.mark.parametrize("table", ["MODULE_NAME_READERS", "MODULE_REGISTRY_READERS", "ENTRYPOINT_PRIVATE_READERS"])
@pytest.mark.allow_direct_assert("a stale allowance must stop the build, not be stored as an expected output")
def test_the_architecture_allowances_name_a_function_the_package_defines(
    table: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry of an allowance table names a function the package defines, or its contract allows nothing."""
    repo = build_heki_contracts.Repo(build_heki_contracts.ROOT, build_heki_contracts.Page([], [], [], []))
    monkeypatch.setattr(build_heki_contracts, table, (*getattr(build_heki_contracts, table), "parser.base:gone"))

    with pytest.raises(
        ValueError, match=r"^architecture contracts allow functions the package does not define: parser\.base:gone$"
    ):
        build_heki_contracts.architecture_contracts(repo)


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
    (tmp_path / "scripts").mkdir()
    repo = build_heki_contracts.Repo(tmp_path, build_heki_contracts.Page([], [], [], []))
    contracts = tmp_path / "contracts.toml"
    _contracts_file(
        contracts,
        [
            *build_heki_contracts.import_boundary_contracts(repo, partial=True),
            *build_heki_contracts.architecture_contracts(repo, partial=True),
        ],
    )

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
    return AttributeFact(owner, attribute, kind, facts, Phase.MODULES, access=access)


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
            "graph-writes",
            "store-op",
            "store-call:",
            "store-read:",
            "store-write:",
        ))
    ]

    assert {name.partition(":")[0] for name, _ in judged} == {
        "graph-writes",
        "store-op",
        "store-call",
        "store-read",
        "store-write",
        "builder",
        "held",
        "table",
    }
    assert [name for name, attribution in judged if attribution != "lexical"] == []


SEEDED_KINDS = f"{build_heki_contracts.PACKAGE}.parser.kinds"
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
        "targets": [f"{build_heki_contracts.PACKAGE}.model.Ref"],
        "allowed_callers": [f"{build_heki_contracts.PACKAGE}.model.name_model.*"],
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
        f"[[{table_kind}]]\n"
        + "".join(f"{key} = {build_heki_contracts._value(value)}\n" for key, value in items.items())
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

    ruff's ``banned-api`` holds ``sys._getframe`` in the same files, which a negated per-file ignore names.
    """
    ignores = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["ruff"]["lint"][
        "per-file-ignores"
    ]
    globs = [glob for glob, rules in ignores.items() if glob.startswith("src/") and "private-member-access" in rules]
    (banned,) = [glob for glob, rules in ignores.items() if "banned-api" in rules]
    head, alternatives, tail = re.fullmatch(r"!(.*)\{(.*)\}(.*)", banned).groups()
    banned_globs = [f"{head}{alternative}{tail}" for alternative in alternatives.split(",")]
    host = tomllib.loads((HAND_WRITTEN / "host_private.toml").read_text(encoding="utf-8"))
    concerns = host["groups"]["host-concerns"]

    def scopes(relative: str) -> tuple[bool, bool, bool]:
        inside = relative.startswith(f"{PACKAGE}/")
        module = relative.removeprefix("src/").removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        return (
            any(fnmatchcase(relative, glob) for glob in globs),
            inside and any(fnmatchcase(module, pattern) for pattern in concerns),
            any(fnmatchcase(relative, glob) for glob in banned_globs),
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

    inside, outside = (True, True, True), (False, False, False)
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
    """The names and code families the ratchet reads in suppression comments are the rules the pinned heki lists."""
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
    repo = build_heki_contracts.Repo(ROOT, build_heki_contracts.Page([], [], [], []))
    producers = {
        str(producer) for table in check_ratchets.heki_tables("readonly-returns") for producer in table["producers"]
    }

    assert producers - build_heki_contracts._package_functions(repo) == set()


DECISION_WRITER = f"{build_heki_contracts.PACKAGE}.parser._phases._DecisionWriter"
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
        f"{build_heki_contracts.PACKAGE}.{phase}",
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
    f"{build_heki_contracts.PACKAGE}.parser._phases._DecisionWriter",
    f"{build_heki_contracts.PACKAGE}.model.base.DataModelFieldBase.has_default_factory",
    f"{build_heki_contracts.PACKAGE}.model.helpers.admits",
    f"{build_heki_contracts.PACKAGE}.types.DataType.admits_none",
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
    modules = f'[groups]\ndecision-modules = ["{build_heki_contracts.PACKAGE}.parser._held_null"]\n'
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
    """Only ``GenerationStore.seal_facts`` builds ``FinalFacts``; only ``Parser``'s body reaches its mangled names."""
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
    """The glue between the passes writes no fact: the parser method a hook calls does, a pass may."""
    _seeded("passes", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [_hand_written_table("store.toml", "effect-boundaries", "pass-glue")])

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


PARSER_CLASS = f"{build_heki_contracts.PACKAGE}.parser.base.Parser"
SEEDED_WHEN_OPTIONS = (
    f"{PARSER_CLASS}.use_annotated",
    f"{PARSER_CLASS}.run_context",
    f"{PARSER_CLASS}._run_context",
    f"{build_heki_contracts.PACKAGE}.parser.base._DEFAULT_RUN_CONTEXT",
    "*.args",
    "*.config",
    "*.with_import",
    f"{build_heki_contracts.PACKAGE}.parser._passes.helpers",
    f"{build_heki_contracts.PACKAGE}.parser._passes._state._FLOORS",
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
    group = f"[groups.pass-when-state]\nentries = {build_heki_contracts._value(state['entries'])}\n"
    _seeded("when_gates", tmp_path)
    contracts = tmp_path / "contracts.toml"
    _contracts_file(contracts, [group, seeded])

    assert_output(_reports(_heki("--output-format", "json", cwd=tmp_path, config=contracts)))


@pytest.mark.allow_direct_assert("a boundary without the help of its kind must fail, not be stored as an output")
def test_each_effect_boundary_carries_the_help_its_ratchet_prints() -> None:
    """The boundaries of each kind print one message, the help that the rise of the kind's baseline sites prints too."""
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
GRAPH_WRITTEN = (FactKind.FACT, FactKind.PRESENTATION, FactKind.CACHE)
"""The kinds of rows whose attributes only the store and its hooks write."""


def _store_table(kind: str, name: str) -> dict[str, list]:
    """Return the contract ``name`` of ``scripts/heki_contracts/store.toml``."""
    (table,) = [table for table in tomllib.loads(STORE.read_text(encoding="utf-8"))[kind] if table["name"] == name]
    return table


@pytest.mark.allow_direct_assert("a row the store contracts miss must fail the test, not be stored as an output")
def test_graph_writes_names_the_attributes_of_the_fact_tables_and_no_other() -> None:
    """``graph-writes`` of store.toml names, as (class, attribute), each fact, presentation and cache row written.

    The rows of the parser run state that no store operation writes are the run's own. A row the contract lacks would
    leave its attribute writable by any function; a name no row holds is a guard of nothing.
    """
    repo = default_repo()
    rows = {
        (row.owner, build_heki_contracts._attribute(repo, row.attribute, row.access))
        for row in ATTRIBUTE_FACTS
        if row.kind in GRAPH_WRITTEN and (row.owner not in PARSER_STATE_OWNERS or row.store_ops)
    }
    named: set[tuple[str, str]] = set()
    for target in _store_table("write-owners", "graph-writes")["targets"]:
        if isinstance(target, str):
            owner, _, attribute = target.partition(".")
            named.add((owner, attribute))
        else:
            named.update((target["classes"].rpartition(".")[2], attribute) for attribute in target["attributes"])

    assert (sorted(rows - named), sorted(named - rows)) == ([], []), (
        "name the row in graph-writes of scripts/heki_contracts/store.toml, or drop the name no row holds"
    )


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
        for name in [
            build_heki_contracts._container(row)
            if row.access is Access.ITEM
            else build_heki_contracts._attribute(repo, row.attribute, row.access)
        ]
    }
    named = set(tomllib.loads(DECISIONS.read_text(encoding="utf-8"))["groups"]["render-facts"]["entries"])

    assert (sorted(rows - named), sorted(named - rows)) == ([], []), (
        "name the row in render-facts of scripts/heki_contracts/decisions.toml, or drop the name no row holds"
    )


@pytest.mark.allow_direct_assert("a builder home the contracts miss must fail the test, not be stored as an output")
def test_the_builder_contracts_hold_the_builder_homes() -> None:
    """The builder contracts of decisions.toml name the tables, held parse methods and marks of ``BUILDER_HOMES``.

    Each is named with the same member of every Protocol of the package that declares it, as heki judges a use through
    a value typed with a Protocol by the Protocol's declaration. A mark that binds a parameter to a constant is a
    project test (`test_keyword_marks_are_made_only_by_their_builders`).
    """
    repo = default_repo()
    protocols = build_heki_contracts._Protocols(repo)
    document = tomllib.loads(DECISIONS.read_text(encoding="utf-8"))

    def named(kind: str, prefix: str) -> list[str]:
        return sorted(
            target for table in document[kind] if table["name"].startswith(prefix) for target in table["targets"]
        )

    def homes(dotted: Iterable[str]) -> list[str]:
        return sorted({target for name in dotted for target in protocols.targets(name)})

    tables = [f"{build_heki_contracts._module(r.table.path)}.{r.table.name}" for r in BUILDER_HOMES if r.table]
    held = [f"{build_heki_contracts._module(h.path)}.{h.name}" for h in held_parse_methods(repo, BUILDER_HOMES)]
    marks = [mark.callee for record in BUILDER_HOMES for mark in record.marks if not mark.keyword]

    assert [named("read-owners", "table:"), named("call-owners", "held:"), named("call-owners", "builder:")] == [
        homes(tables),
        homes(held),
        homes(marks),
    ]


@pytest.mark.allow_direct_assert("a run-state class the when boundary misses must fail the test, not be stored")
def test_pass_when_state_names_the_classes_of_the_run_state() -> None:
    """``pass-when-state`` of pass_when.toml names every class of ``parser/_passes/_state.py`` but the two views."""
    state = f"{PACKAGE_NAME}.parser._passes._state"
    classes = build_heki_contracts._Classes(default_repo()).modules[state]
    document = tomllib.loads((HAND_WRITTEN / "pass_when.toml").read_text(encoding="utf-8"))

    assert sorted(document["groups"]["pass-when-state"]["entries"]) == sorted(
        f"{state}.{name}.*" for name in classes if name not in {"_ParseArgs", "ParseConfigView"}
    )


@pytest.mark.allow_direct_assert("a fact write the glue contract misses must fail the test, not be stored")
def test_pass_glue_covers_the_hooks_of_the_pipeline_tables_and_the_fact_rows() -> None:
    """``pass-glue`` of store.toml scopes every hook of the pipeline tables and forbids every fact row's write.

    heki selects what a ``HookCall`` of ``parser/_passes/_tables.py`` runs (``passed-to``): the function of
    ``late(f)`` and the parser method its lambda calls on ``self``. The parser method of the name of a ``late(f)`` hook,
    which ``f`` calls through its host Protocol, heki does not reach, so the scopes name it. A fact row of a class
    outside the graph classes it names (``Class.*``) is named itself.
    """
    glue = _store_table("effect-boundaries", "pass-glue")
    repo = default_repo()
    classes = build_heki_contracts._Classes(repo)
    model = repo.model(f"{PACKAGE}/parser/_passes/_tables.py")
    pipeline = f"{PACKAGE_NAME}.parser._pipeline"
    hooks = {
        scope
        for call in ast.walk(model.tree)
        if isinstance(call, ast.Call) and model.origin(call.func) == f"{pipeline}.HookCall"
        for name, run in [call.args[:2]]
        if isinstance(name, ast.Constant) and isinstance(run, ast.Call) and model.origin(run.func) == f"{pipeline}.late"
        for scope in classes.definers(f"{PACKAGE_NAME}.parser.base.Parser", f"_{name.value}")
    }
    scopes = {scope for scope in glue["scopes"] if isinstance(scope, str)}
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

    assert (sorted(hooks - scopes), sorted(outside - forbidden)) == ([], [])


PACKAGE_NAME = build_heki_contracts.PACKAGE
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
"""The methods that initialize an object of their class, whose writes on it are no writes of the graph (heki 0.28.0
left them out of ``unlisted-dict-keys``)."""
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
    for rel, module in sorted(build_heki_contracts._package_modules(repo).items()):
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
def _package_classes() -> build_heki_contracts._Classes:
    """Return the classes of the package with their bases read by origin."""
    return build_heki_contracts._Classes(default_repo())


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


def backend_names(
    module: str, model: SourceModule, calls: Iterable[tuple[ast.Call, frozenset[str]]]
) -> Iterator[tuple[ast.Call, str, str]]:
    """Yield each call that names a concrete backend by ``module`` or asks for a TypedDict construct.

    Each comes with its caller and the argument: ``module='<backend module>'`` or ``construct='<construct>'``.
    """
    backends = [f"{PACKAGE_NAME}.model.{root}" for root in sorted(CONCRETE_BACKEND_ROOTS)]
    for call, callees in calls:
        named = _constant(_bound(call, "module", callees))
        if isinstance(named, str) and any(named == b or named.startswith(f"{b}.") for b in backends):
            yield call, _caller(module, model, call), f"module={named!r}"
        for reader in (reader for reader in REQUIREMENT_READERS if _names(call, callees, reader)):
            construct = _constant(_bound(call, "construct", [reader]))
            if isinstance(construct, str) and fnmatchcase(construct, TYPED_DICT_CONSTRUCTS):
                yield call, _caller(module, model, call), f"construct={construct!r}"


def cached_properties(model: SourceModule, scope: ModelScope) -> list[ModelScope]:
    """Return the methods of a class scope decorated with ``functools.cached_property`` (read by origin)."""
    return [
        child
        for child in scope.children
        if child.kind == "function"
        and isinstance(child.node, ast.stmt)
        and "functools.cached_property" in model.decorator_origins(child.node)
    ]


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
        allowed = [f"{build_heki_contracts._module(home.path)}.{home.name}" for home in (record.builder, *record.parts)]
        prefix = build_heki_contracts._module(f"{record.within}__init__.py")
        for mark in (mark for mark in record.marks if mark.keyword):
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

    A ``module`` string naming a concrete backend (`CONCRETE_BACKEND_ROOTS` under ``model``) or a module below one,
    bound by keyword, in a ``**`` dict display or by position where the callee has the parameter, and a call of a
    requirement reader with a ``construct`` of `TYPED_DICT_CONSTRUCTS`, are findings in every module of the parser
    layers (``parser`` and ``parser-passes``, as heki's contract named them): the backend declares a neutral capability
    instead.
    """
    layers = build_heki_contracts.import_layers(default_repo())
    parsers = tuple(sorted([*layers["parser"], *layers["parser-passes"]]))
    found = [
        (caller, argument)
        for rel, module, model in _modules(parsers)
        if module in parsers
        for _, caller, argument in backend_names(module, model, _calls(rel, model))
    ]

    assert found == [], "parser code must query a neutral capability, not a backend or a TypedDict construct"


@pytest.mark.allow_direct_assert("a cached property outside the cache rows must fail, not be stored as an output")
def test_no_fact_row_owner_caches_a_property_no_cache_row_names() -> None:
    """A ``cached_property`` writes its own name into ``__dict__``, outside the generation store.

    On every class of the package named as an owner of a row of scripts/fact_tables.py outside the parser run state,
    and on every class deriving from one (bases read by origin), a method decorated with ``functools.cached_property``
    is one a cache row names on the class or on a class it derives from: its value is a cache of the class, never a
    fact of the graph.
    """
    classes = build_heki_contracts._Classes(default_repo())
    owners = {row.owner for row in ATTRIBUTE_FACTS if row.owner not in PARSER_STATE_OWNERS}
    named = {(row.owner, row.attribute) for row in ATTRIBUTE_FACTS if row.access is Access.CACHED_PROPERTY}
    found = []
    for name, (model, scope) in sorted(classes._scopes.items()):
        lineage = [base.rpartition(".")[2] for base in classes.lineage(name) if base in classes.bases]
        if not owners.intersection(lineage):
            continue
        found += [
            f"{name}.{method}"
            for child in cached_properties(model, scope)
            for method in [child.qualname.rpartition(".")[2]]
            if not any((base, method) in named for base in lineage)
        ]

    assert found == [], "compute the value without caching it on the object, or add a cache row that names it"


def unlisted_key_writes(root: Path, rows: Iterable[AttributeFact]) -> tuple[list[str], list[tuple[str, str]]]:
    """Return the writes of ``__dict__`` keys no write-owners row names, in the package under ``root``.

    heki lists each ``__dict__`` item write on a known class as a ``dict_direct`` write; on a value it cannot tie to a
    class the write is an unresolved one by the key's name, with a ``__dict__`` subscript at its place. A class is an
    owner by its name or the name of a class of the package it derives from (as in heki, through bases read by origin).
    The generation store module may write any key, and a class's `INITIALIZERS` any key of the object they initialize.
    The first list holds the writes on an owner, the second the writes on a value of unknown class, by writer and key.
    """
    repo = build_heki_contracts.Repo(root, build_heki_contracts.Page([], [], [], []))
    named: dict[str, set[str]] = {}
    for row in rows:
        named.setdefault(row.owner, set()).add(build_heki_contracts._attribute(repo, row.attribute, row.access))
    keys = {key for owned in named.values() for key in owned}
    classes = build_heki_contracts._Classes(repo)
    on_owners: list[str] = []
    unresolved: list[tuple[str, str]] = []
    for scope in _inspect(root):
        if scope["module"] == STORE_MODULE:
            continue
        for write in scope["writes"]["attrs"]:
            owners = [name.rpartition(".")[2] for name in classes.lineage(write["class"]) if name in classes.bases]
            described = [owner for owner in owners if owner in named]
            holder, _, method = scope["fqn"].rpartition(".")
            if (
                write["direct"]
                and write["kind"] == "dict_direct"
                and described
                and not (method in INITIALIZERS and classes.derives(holder, write["class"]))
                and not any(write["attr"] in named[owner] for owner in described)
            ):
                on_owners.append(f"{scope['fqn']} writes {write['class']}.__dict__[{write['attr']!r}]")
        lines = Path(root, scope["path"]).read_text(encoding="utf-8").splitlines()
        unresolved.extend(
            (scope["fqn"], access["name"])
            for access in scope["unresolved"]
            if access["access"] == "write"
            and "__dict__[" in lines[access["at"]["line"] - 1]
            and access["name"] not in keys
        )
    return sorted(on_owners), sorted(unresolved)


@needs("heki")
@pytest.mark.allow_direct_assert("an unlisted key must fail the test, not be stored as an expected output")
def test_every_dict_key_the_package_writes_on_a_row_owner_has_a_row() -> None:
    """A write of a ``__dict__`` key on an owner of a row, or on a value of unknown class, writes a key a row names.

    `unlisted_key_writes` reads the writes as heki lists them.
    """
    assert unlisted_key_writes(ROOT, ATTRIBUTE_FACTS) == ([], []), "add a row for the key to scripts/fact_tables.py"


@needs("heki")
def test_the_dict_key_check_finds_every_form_of_the_seeded_package(tmp_path: Path) -> None:
    """`unlisted_key_writes` finds every form of a write of a key no row names in the seeded package ``keys``.

    The package's docstrings list the forms; a key a row names, a bookkeeping key, a mutation of an entry and a
    namespace no row describes are no finding.
    """
    _seeded("keys", tmp_path)
    on_owners, unresolved = unlisted_key_writes(tmp_path, SEEDED_KEY_ROWS)

    assert_output(
        "".join(f"{line}\n" for line in [*on_owners, *(f"{fqn} writes ?.__dict__[{key!r}]" for fqn, key in unresolved)])
    )


def inherited_rows(root: Path, rows: Iterable[AttributeFact]) -> list[str]:
    """Return the rows, as ``<owner>.<attribute>``, that name an attribute no class of the owner's name declares.

    A class of the owner's name or one deriving from it declares the attribute.

    A class declares what its body binds or annotates and what the code writes on a value of the class (``self.x =
    ...``, a ``__dict__`` item, as ``heki inspect --project`` lists the writes); a ``__dict__`` key written on a value
    of unknown class is declared by no class, and a row names it. A row whose classes of its owner's name
    declare nothing of the name names the attribute of a base class, or nothing at all: only the rows that
    ``graph-writes`` of ``store.toml`` names are also heki's error then (``unmatched-contract-entries``), so the
    bookkeeping rows are held here.
    """
    repo = build_heki_contracts.Repo(root, build_heki_contracts.Page([], [], [], []))
    classes = build_heki_contracts._Classes(repo)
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
        attribute = (
            build_heki_contracts._container(row)
            if row.access is Access.ITEM
            else build_heki_contracts._attribute(repo, row.attribute, row.access)
        )
        holders = [
            name for name in classes.bases if any(classes.derives(name, owner) for owner in by_name.get(row.owner, []))
        ]
        if attribute not in keys and not any(attribute in declared.get(holder, ()) for holder in holders):
            found.append(f"{row.owner}.{row.attribute}")
    return found


@needs("heki")
@pytest.mark.allow_direct_assert("a row on a class that does not declare its attribute must fail, not be stored")
def test_each_row_names_the_class_that_declares_its_attribute() -> None:
    """A row names a class that declares its attribute, not one that only inherits it or one that has none."""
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


@pytest.mark.allow_direct_assert("a class deriving from a Host must fail the test, not be stored as an output")
def test_every_class_deriving_from_a_host_is_a_host() -> None:
    """A class of the package that derives from a ``*Host`` class is named ``*Host`` itself.

    The host contracts let a concern module reach a private member through a value typed with a ``*Host`` Protocol
    (``allowed-protocols``), and heki takes in every class deriving from one; so a subprotocol or an implementation
    named otherwise would open the members of the classes it derives from.
    """
    classes = build_heki_contracts._Classes(default_repo())
    found = sorted(
        name
        for name in classes.bases
        if not name.endswith(HOST_SUFFIX) and any(base.endswith(HOST_SUFFIX) for base in classes.lineage(name)[1:])
    )

    assert found == [], "name the class *Host, or reach the members through a Host the concern module declares"
