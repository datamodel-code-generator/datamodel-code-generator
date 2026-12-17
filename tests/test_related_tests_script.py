"""Select related tests of temporary git repositories through the script's CLI."""

from __future__ import annotations

import sqlite3
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts import related_tests
from tests.conftest import assert_output

ROOT = Path(__file__).resolve().parents[1]
GIT = ["git", "-c", "user.name=CI", "-c", "user.email=ci@example.com", "-c", "commit.gpgsign=false"]
SRC = "src/datamodel_code_generator"
TEST = "def test_one() -> None:\n    pass\n\n\ndef test_two() -> None:\n    pass\n"
RULES = """
[[rule]]
id = "docs-to-guide"
prs = [1]
incident = "a guide fragment broke the guide's check"
paths = ["docs/data/*"]
tests = ["tests/test_guide.py", "tests/test_gone.py"]

[[rule]]
id = "added-inputs"
incident = "an added input repeated another"
paths = ["tests/data/*"]
exclude = ["tests/data/expected/*"]
status = "A"
tests = ["tests/test_guide.py::test_two"]

[[rule]]
id = "pattern-lines"
incident = "a change to patterns failed a test"
paths = ["src/*"]
pattern = "(pattern|regex)"
tests = ["tests/test_guide.py::test_one"]
envs = ["dispatch"]

[[rule]]
id = "guide-envs"
prs = [2]
incident = "a guide fragment needed the nightly lane"
paths = ["docs/data/*"]
envs = ["nightly-tier", "py312-nocov-parallel"]

[[rule]]
id = "removed-tests-envs"
prs = [3]
incident = "a deleted test stayed listed in a pinned lane"
paths = ["tests/*.py"]
status = "D"
envs = ["client-httpx2-min-e2e"]

[[rule]]
id = "source-envs"
prs = [4]
incident = "a change to patterns failed on a lane"
paths = ["src/*"]
pattern = "(pattern|regex)"
envs = ["py312-nocov-parallel", "client-httpx2-min-e2e"]
"""
TOX = """[tox]
env_list = fix

[testenv]
deps = x

[testenv:fix]

[testenv:py{311,312}{,-nocov}-parallel]

[testenv:client-httpx2-{min,max}-e2e]
"""
UNITS = "tests/test_units.py"
MODULE = """\"\"\"Units.\"\"\"

import json
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

_A = 1
_B = [_A]
_C = [item for item in _B]
_PAIR = tuple("ab")
_KEY = lambda item: sorted(item)
_CASES = []


def _register(function):
    _CASES.append(function)
    return function


@_register
def _case():
    return 1


def _helper():
    return _B


@pytest.fixture
def data():
    return 1


def test_constant():
    assert _A


def test_helper():
    assert _helper()


@pytest.mark.parametrize("case", _CASES)
def test_registered(case):
    assert case()


def test_loads():
    assert json.loads("1")


def test_plain():
    pass


if __name__ == "__main__":
    pass
"""
NEW_TESTS = "".join(f"\n\ndef test_target_{n}():\n    assert _TARGET\n" for n in range(3))
DYNAMIC_TESTS = """

def test_globals():
    assert globals()


def test_exec():
    exec("".join(["_", "B"]))


def test_exec_in_a_namespace():
    exec("x = 1", {})
"""
FIXTURES = """

from tests.servers import local_server

server = make_fixture("one")


def test_requests_an_imported_fixture(local_server):
    pass


def test_requests_a_made_fixture(server):
    pass
"""
EVALUATED = """

def test_eval_in_no_namespace():
    assert eval("".join(["_", "A"]), None)


def test_exec_in_unpacked_namespaces(spaces):
    exec("".join(["_", "A"]), *spaces)
"""
GUARDED = """

if __name__ != "__main__":
    _E = 1
"""
MAIN_ELSE = """

if __name__ == "__main__":
    pass
else:
    _E = 1
"""
NAMESPACE = """VALUE = 1
NAMESPACE = locals()


def test_value():
    assert NAMESPACE["".join(["VA", "LUE"])] == 1
"""
SUBCLASS_HOOK = """REGISTRY = []


class _Base:
    def __init_subclass__(cls):
        REGISTRY.append(cls.VALUE)


class _Case(_Base):
    VALUE = 1


def test_registry():
    assert REGISTRY == [1]
"""
ITERATOR = """_ITER = iter([1])
_UNUSED = list(_ITER)


def test_iterator():
    assert list(_ITER) == []
"""
IMPORT_ORDER = """import tests.configure as configure
from tests.settings import MODE


def test_mode():
    assert configure is not None
    assert MODE == "two"
"""
RESET = """

def _reset():
    global _A
    _A = 0
    _B[0] = 0


_RESET = _reset()
"""
SHARED = "tests/test_shared.py"
SHARED_MODULE = """import pytest

NAME = [1]
OTHER = 2


def _helper():
    return NAME


@pytest.fixture
def shared_server():
    return OTHER


def test_name():
    assert NAME
"""
NAME_CHANGED = {SHARED: SHARED_MODULE.replace("NAME = [1]", "NAME = [1, 2]")}
HELPERS = "tests/helpers.py"
HELPERS_CHANGED = {HELPERS: "NAME = [1, 2]\nOTHER = 2\n"}


def _tests(header: str, **bodies: str) -> str:
    """Return a test module: the header, then a `test_<name>` asserting each body."""
    return header + "".join(f"\n\ndef test_{name}():\n    assert {body}\n" for name, body in bodies.items())


def _importers(modules: dict[str, str]) -> dict[str, str]:
    """Return the base of an importer case: the shared test module and the importing modules under tests/."""
    return {SHARED: SHARED_MODULE, **{f"tests/{path}": text for path, text in modules.items()}}


BASE = {
    f"{SRC}/__init__.py": "",
    f"{SRC}/parser/jsonschema.py": "value = 1\n",
    f"{SRC}/parser/_names.py": "value = 1\n",
    f"{SRC}/parser/other.py": "value = 1\n",
    "scripts/build_it.py": "value = 1\n",
    "scripts/plain.py": "value = 1\n",
    "tests/parser/test_jsonschema.py": TEST,
    "tests/parser/test_names.py": TEST,
    "tests/test_build_it_script.py": TEST,
    "tests/test_guide.py": TEST,
    "tests/test_ci_workflow.py": TEST,
    "tests/main/test_cli_fast_paths.py": TEST,
    "tests/data/expected/main/cli_fast_paths/fast_paths_load_these_modules[version].txt": (
        '{\n  "package": [\n    "datamodel_code_generator",\n    "datamodel_code_generator.parser.listed",\n'
        '    "datamodel_code_generator.sub"\n  ]\n}\n'
    ),
    "tests/data/expected/main/cli_fast_paths/version_fast_path.txt": '"datamodel_code_generator.parser.jsonschema"\n',
    f"{SRC}/sub/__init__.py": "",
    f"{SRC}/parser/listed.py": "value = 1\n",
    "docs/data/a.json": "{}\n",
    "tests/data/old.json": "{}\n",
    "related_tests.toml": RULES,
    "tox.ini": TOX,
}
CASES: dict[str, dict[str, dict[str, str | None]]] = {
    "mirror-of-a-module": {"head": {f"{SRC}/parser/jsonschema.py": "value = 2\n"}},
    "mirror-of-a-private-module": {"head": {f"{SRC}/parser/_names.py": "value = 2\n"}},
    "module-without-a-mirror": {"head": {f"{SRC}/parser/other.py": "value = 2\n"}},
    "mirror-of-a-script": {"head": {"scripts/build_it.py": "value = 2\n"}},
    "script-without-a-mirror": {"head": {"scripts/plain.py": "value = 2\n"}},
    "deleted-module": {"head": {f"{SRC}/parser/jsonschema.py": None}},
    "row-by-path": {"head": {"docs/data/a.json": '{"a": 1}\n'}},
    "row-by-added-path": {"head": {"tests/data/new.json": "{}\n"}},
    "row-status-modified": {"head": {"tests/data/old.json": '{"a": 1}\n'}},
    "row-excluded-path": {"head": {"tests/data/expected/new.txt": "x\n"}},
    "row-pattern-added-line": {"head": {f"{SRC}/parser/other.py": "value = 2  # the pattern\n"}},
    "row-pattern-removed-line": {
        "base": {f"{SRC}/parser/other.py": "value = 1  # regex\n"},
        "head": {f"{SRC}/parser/other.py": "value = 1\n"},
    },
    "row-pattern-absent": {"head": {f"{SRC}/parser/other.py": "value = 2\n"}},
    "row-by-a-non-ascii-path": {"head": {"tests/data/\u00e9.json": "{}\n"}},
    "fast-path-listed-module": {"head": {f"{SRC}/parser/listed.py": "value = 2\n"}},
    "fast-path-listed-package": {"head": {f"{SRC}/sub/__init__.py": "value = 2\n"}},
    "fast-path-listed-top-package": {"head": {f"{SRC}/__init__.py": "value = 2\n"}},
    "fast-path-unlisted-module": {"head": {f"{SRC}/parser/_names.py": "value = 2\n"}},
    "fast-path-deleted-module": {"head": {f"{SRC}/parser/listed.py": None}},
    "fast-path-list-edited": {
        "head": {"tests/data/expected/main/cli_fast_paths/fast_paths_load_these_modules[version].txt": "{}\n"}
    },
    "added-test-function": {"head": {"tests/test_guide.py": TEST + "\n\ndef test_three() -> None:\n    pass\n"}},
    "changed-test-function": {"head": {"tests/test_guide.py": TEST.replace("pass\n", "assert True\n", 1)}},
    "changed-test-class": {
        "base": {"tests/test_suite.py": "class TestIt:\n    def test_one(self) -> None:\n        pass\n"},
        "head": {"tests/test_suite.py": "class TestIt:\n    def test_one(self) -> None:\n        assert True\n"},
    },
    "changed-parametrized-test": {
        "base": {"tests/test_cases.py": '@pytest.mark.parametrize("x", [1])\ndef test_x(x: int) -> None:\n    pass\n'},
        "head": {
            "tests/test_cases.py": '@pytest.mark.parametrize("x", [1, 2])\ndef test_x(x: int) -> None:\n    pass\n'
        },
    },
    "removed-test-function": {"head": {"tests/test_guide.py": TEST.partition("\n\n\n")[0] + "\n"}},
    "changed-module-level-code": {"head": {"tests/test_guide.py": "import os\n\n\n" + TEST}},
    "changed-module-constant": {"base": {UNITS: MODULE}, "head": {UNITS: MODULE.replace("_A = 1", "_A = 2")}},
    "changed-constant-through-a-helper": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("_B = [_A]", "_B = [_A, 2]")},
    },
    "changed-helper-body": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("return _B", "return list(_B)")},
    },
    "changed-helper-a-decorator-registers": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("return 1\n\n\ndef _helper", "return 2\n\n\ndef _helper")},
    },
    "added-constant-used-by-added-tests": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("_A = 1\n", '_A = 1\n_TARGET = ["--target", "2"]\n') + NEW_TESTS},
    },
    "removed-module-constant": {"base": {UNITS: MODULE}, "head": {UNITS: MODULE.replace("_A = 1\n", "")}},
    "added-import": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("import json\n", "import json\nimport os\n")},
    },
    "moved-import": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("import json\n", "").replace("import pytest\n", "import json\nimport pytest\n")},
    },
    "import-binding-another-object": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("import json\n", "import ujson as json\n")},
    },
    "changed-type-checking-import": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("from pathlib import Path", "from pathlib import Path, PurePath")},
    },
    "changed-fixture": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("def data():\n    return 1", "def data():\n    return 2")},
    },
    "added-module-level-call": {"base": {UNITS: MODULE}, "head": {UNITS: MODULE + '\nprint("x")\n'}},
    "added-pytestmark": {"base": {UNITS: MODULE}, "head": {UNITS: MODULE + "\npytestmark = pytest.mark.slow\n"}},
    "changed-constant-a-module-level-statement-reads": {
        "base": {UNITS: MODULE + "\nassert _A\n"},
        "head": {UNITS: MODULE.replace("_A = 1", "_A = 2") + "\nassert _A\n"},
    },
    "changed-constant-beside-a-test-reading-globals": {
        "base": {UNITS: MODULE + DYNAMIC_TESTS},
        "head": {UNITS: MODULE.replace("_B = [_A]", "_B = [_A, 2]") + DYNAMIC_TESTS},
    },
    "changed-helper-run-at-import-that-sets-a-global": {
        "base": {UNITS: MODULE + RESET},
        "head": {UNITS: MODULE + RESET.replace("_A = 0", "_A = 3")},
    },
    "changed-statements-on-one-line": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("_A = 1", "_A = 2; _D = 0")},
    },
    "changed-module-docstring": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("Units.", "The units.")},
    },
    "changed-fixture-requested-by-a-parameter": {
        "base": {UNITS: MODULE + FIXTURES},
        "head": {UNITS: MODULE + FIXTURES.replace("tests.servers", "tests.other_servers")},
    },
    "changed-import-kept-for-its-effect": {
        "base": {UNITS: MODULE.replace("import pytest\n", "import pytest\n\nfrom tests.helpers import isolate_env\n")},
        "head": {UNITS: MODULE.replace("import pytest\n", "import pytest\n\nfrom tests.other import isolate_env\n")},
    },
    "changed-import-a-type-checking-block-reads": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("from typing import", "from typing_extensions import")},
    },
    "removed-submodule-import-kept-for-its-effect": {
        "base": {UNITS: MODULE.replace("import json\n", "import json\nimport json.decoder\n")},
        "head": {UNITS: MODULE},
    },
    "added-star-import": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("import json\n", "import json\nfrom os.path import *\n")},
    },
    "changed-constant-beside-tests-evaluating-in-the-module": {
        "base": {UNITS: MODULE + EVALUATED},
        "head": {UNITS: MODULE.replace("_A = 1", "_A = 2") + EVALUATED},
    },
    "changed-code-under-a-guard-other-than-main": {
        "base": {UNITS: MODULE + GUARDED},
        "head": {UNITS: MODULE + GUARDED.replace("_E = 1", "_E = 2")},
    },
    "changed-else-of-a-main-guard": {
        "base": {UNITS: MODULE + MAIN_ELSE},
        "head": {UNITS: MODULE + MAIN_ELSE.replace("_E = 1", "_E = 2")},
    },
    "changed-argument-of-a-method-call-at-import": {
        "base": {UNITS: MODULE + "\n_INIT = _B.append(1)\n"},
        "head": {UNITS: MODULE + "\n_INIT = _B.append(2)\n"},
    },
    "moved-import-across-a-statement": {
        "base": {UNITS: MODULE},
        "head": {UNITS: MODULE.replace("import json\n", "").replace("_A = 1\n", "_A = 1\nimport json\n")},
    },
    "changed-value-a-locals-namespace-holds": {
        "base": {"tests/test_namespace.py": NAMESPACE},
        "head": {"tests/test_namespace.py": NAMESPACE.replace("VALUE = 1", "VALUE = 2")},
    },
    "changed-class-a-base-hook-registers": {
        "base": {"tests/test_registry.py": SUBCLASS_HOOK},
        "head": {"tests/test_registry.py": SUBCLASS_HOOK.replace("VALUE = 1", "VALUE = 2")},
    },
    "changed-constructor-call-of-an-iterator": {
        "base": {"tests/test_iterator.py": ITERATOR},
        "head": {"tests/test_iterator.py": ITERATOR.replace("list(_ITER)\n\n", "[]\n\n")},
    },
    "swapped-imports": {
        "base": {"tests/test_mode.py": IMPORT_ORDER},
        "head": {
            "tests/test_mode.py": IMPORT_ORDER.replace(
                "import tests.configure as configure\nfrom tests.settings import MODE\n",
                "from tests.settings import MODE\nimport tests.configure as configure\n",
            )
        },
    },
    "changed-test-named-fixture": {
        "base": {
            "tests/test_guide.py": "import pytest\n\n\n@pytest.fixture\ndef test_data() -> int:\n    return 1\n\n\n"
            + TEST
        },
        "head": {
            "tests/test_guide.py": "import pytest\n\n\n@pytest.fixture\ndef test_data() -> int:\n    return 2\n\n\n"
            + TEST
        },
    },
    "changed-blank-line-only": {"head": {"tests/test_guide.py": TEST.replace("\n\n\n", "\n\n\n\n")}},
    "changed-helper-module": {
        "base": {"tests/helpers.py": "value = 1\n"},
        "head": {"tests/helpers.py": "value = 2\n"},
    },
    "changed-test-module-with-a-syntax-error": {"head": {"tests/test_guide.py": TEST + "def broken(:\n"}},
    "added-test-helper": {"head": {"tests/helpers.py": "value = 1\n"}},
    "deleted-test-module": {"head": {"tests/test_guide.py": None}},
    "test-input-under-data": {"head": {"tests/data/python/model.py": "value = 1\n"}},
    "imported-name-used-in-a-test": {
        "base": _importers({
            "test_user.py": _tests("from tests.test_shared import NAME, OTHER\n", name="NAME", other="OTHER")
        }),
        "head": NAME_CHANGED,
    },
    "imported-name-in-a-value-of-the-importer": {
        "base": _importers({
            "test_user.py": _tests(
                "from tests.test_shared import NAME\n\nCASES = [NAME]\n", cases="CASES", plain="True"
            )
        }),
        "head": NAME_CHANGED,
    },
    "imported-helper-called-by-a-helper-of-the-importer": {
        "base": _importers({
            "test_user.py": _tests(
                "from tests.test_shared import _helper\n\n\ndef _wrap():\n    return _helper()\n",
                wrap="_wrap()",
                plain="True",
            )
        }),
        "head": {SHARED: SHARED_MODULE.replace("return NAME", "return [*NAME]")},
    },
    "imported-name-under-an-alias": {
        "base": _importers({
            "test_user.py": _tests("from tests.test_shared import NAME as ALIAS\n", alias="ALIAS", plain="True")
        }),
        "head": NAME_CHANGED,
    },
    "imported-module": {
        "base": _importers({
            "test_user.py": _tests("import tests.test_shared\n", attribute="tests.test_shared.NAME", plain="True")
        }),
        "head": NAME_CHANGED,
    },
    "imported-module-by-a-star-import": {
        "base": _importers({"test_user.py": _tests("from tests.test_shared import *\n", star="NAME", plain="True")}),
        "head": NAME_CHANGED,
    },
    "imported-module-under-an-alias": {
        "base": _importers({
            "test_user.py": _tests("import tests.test_shared as shared\n", attribute="shared.NAME", plain="True")
        }),
        "head": NAME_CHANGED,
    },
    "module-imported-from-its-package": {
        "base": _importers({
            "test_user.py": _tests("from tests import test_shared\n", attribute="test_shared.NAME", plain="True")
        }),
        "head": NAME_CHANGED,
    },
    "imported-name-by-a-relative-import": {
        "base": _importers({"test_user.py": _tests("from .test_shared import NAME\n", name="NAME", plain="True")}),
        "head": NAME_CHANGED,
    },
    "imported-name-through-a-chain-of-test-modules": {
        "base": _importers({
            "test_middle.py": _tests(
                "from tests.test_shared import NAME\n\nWRAPPED = [NAME]\n", wrapped="WRAPPED", plain="True"
            ),
            "test_user.py": _tests("from tests.test_middle import WRAPPED\n", wrapped="WRAPPED", plain="True"),
        }),
        "head": NAME_CHANGED,
    },
    "imported-name-re-exported-by-a-package": {
        "base": _importers({
            "support/__init__.py": "from tests.test_shared import NAME\n\nVALUE = 1\n",
            "test_user.py": _tests("from tests.support import NAME, VALUE\n", name="NAME", value="VALUE"),
        }),
        "head": NAME_CHANGED,
    },
    "imported-fixture-requested-by-the-importer": {
        "base": _importers({
            "test_user.py": (
                "from tests.test_shared import shared_server\n\n\n"
                "def test_server(shared_server):\n    assert shared_server\n"
            )
        }),
        "head": {SHARED: SHARED_MODULE.replace("return OTHER", "return OTHER + 1")},
    },
    "imported-name-in-a-fixture-of-a-conftest": {
        "base": _importers({
            "conftest.py": (
                "import pytest\n\nfrom tests.test_shared import NAME\n\n\n"
                "@pytest.fixture\ndef name():\n    return NAME\n"
            ),
            "test_user.py": "def test_name(name):\n    assert name\n",
        }),
        "head": NAME_CHANGED,
    },
    "changed-name-of-a-helper-module-imported-by-a-conftest": {
        "base": {
            HELPERS: "NAME = [1]\nOTHER = 2\n",
            "tests/sub/conftest.py": (
                "import pytest\n\nfrom tests.helpers import NAME\n\n\n@pytest.fixture\ndef name():\n    return NAME\n"
            ),
            "tests/sub/test_near.py": "def test_near(name):\n    assert name\n",
            "tests/sub/deeper/test_far.py": "def test_far():\n    assert True\n",
            "tests/test_outside.py": "def test_outside():\n    assert True\n",
        },
        "head": HELPERS_CHANGED,
    },
    "changed-name-of-a-helper-module-used-in-a-test": {
        "base": {
            HELPERS: "NAME = [1]\nOTHER = 2\n",
            "tests/test_user.py": _tests("from tests.helpers import NAME, OTHER\n", name="NAME", other="OTHER"),
            "tests/test_unrelated.py": _tests("", plain="True"),
        },
        "head": HELPERS_CHANGED,
    },
    "changed-name-of-a-helper-module-imported-by-another-helper": {
        "base": {
            HELPERS: "NAME = [1]\nOTHER = 2\n",
            "tests/support.py": "from tests.helpers import NAME\n\nVALUE = [NAME]\n",
            "tests/test_user.py": _tests("from tests.support import VALUE\n", value="VALUE", plain="True"),
        },
        "head": HELPERS_CHANGED,
    },
    "changed-helper-module-that-runs-code-at-import": {
        "base": {
            HELPERS: "NAME = [1]\nprint('a')\n",
            "tests/test_user.py": _tests("from tests.helpers import NAME\n", name="NAME", plain="True"),
        },
        "head": {HELPERS: "NAME = [1]\nprint('b')\n"},
    },
    "changed-conftest-below-a-directory": {
        "base": {
            "tests/sub/conftest.py": "import pytest\n\n\n@pytest.fixture\ndef value():\n    return 1\n",
            "tests/sub/test_near.py": "def test_near(value):\n    assert value\n",
            "tests/sub/deeper/test_far.py": "def test_far():\n    assert True\n",
            "tests/sub/support.py": "VALUE = 1\n",
            "tests/test_outside.py": "def test_outside():\n    assert True\n",
        },
        "head": {"tests/sub/conftest.py": "import pytest\n\n\n@pytest.fixture\ndef value():\n    return 2\n"},
    },
    "changed-plugin-module-registered-by-a-conftest": {
        "base": {
            "tests/sub/conftest.py": 'pytest_plugins = ("tests.sub.plugin",)\n',
            "tests/sub/plugin.py": "def pytest_configure(config):\n    pass\n",
            "tests/sub/test_near.py": "def test_near():\n    assert True\n",
            "tests/sub/deeper/test_far.py": "def test_far():\n    assert True\n",
            "tests/test_outside.py": "def test_outside():\n    assert True\n",
        },
        "head": {"tests/sub/plugin.py": "def pytest_configure(config):\n    config.value = 1\n"},
    },
    "changed-plugin-module-registered-as-a-string": {
        "base": {
            "tests/sub/conftest.py": 'pytest_plugins = "tests.sub.plugin"\n',
            "tests/sub/plugin.py": "VALUE = 1\n",
            "tests/sub/test_near.py": "def test_near():\n    assert True\n",
        },
        "head": {"tests/sub/plugin.py": "VALUE = 2\n"},
    },
    "changed-module-that-no-conftest-registers": {
        "base": {
            "tests/sub/conftest.py": 'pytest_plugins = ("tests.sub.plugin",)\n',
            "tests/sub/plugin.py": "VALUE = 1\n",
            "tests/sub/other.py": "def pytest_configure(config):\n    pass\n",
            "tests/sub/test_near.py": "def test_near():\n    assert True\n",
        },
        "head": {"tests/sub/other.py": "def pytest_configure(config):\n    config.value = 1\n"},
    },
    "nothing-changed": {"head": {}},
}
ENV_CASES: dict[str, dict[str, dict[str, str | None]]] = {
    "row-by-path": {"head": {"docs/data/a.json": '{"a": 1}\n'}},
    "row-by-pattern": {"head": {f"{SRC}/parser/other.py": "value = 2  # the regex\n"}},
    "environment-asked-by-two-rows": {
        "head": {"docs/data/a.json": '{"a": 1}\n', f"{SRC}/parser/other.py": "value = 2  # the regex\n"}
    },
    "row-by-deleted-status": {"head": {"tests/test_guide.py": None}},
    "row-pattern-absent": {"head": {f"{SRC}/parser/other.py": "value = 2\n"}},
    "row-with-tests-only": {"head": {"tests/data/new.json": "{}\n"}},
    "nothing-changed": {"head": {}},
}


def _git(repository: Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=repository, check=True, capture_output=True)


def _write(repository: Path, files: dict[str, str | None]) -> None:
    for name, content in files.items():
        path = repository / name
        if content is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", errors="surrogateescape")


def _repository(tmp_path: Path, base: dict[str, str | None], head: dict[str, str | None]) -> Path:
    """Build a repository with a `base` commit and a `head` commit that applies `head` on top."""
    repository = tmp_path / "repository"
    repository.mkdir()
    _git(repository, "init", "-q", "-b", "main")
    _write(repository, {**BASE, **base})
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "-m", "base")
    _git(repository, "tag", "base")
    _write(repository, head)
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "--allow-empty", "-m", "head")
    return repository


def _select(repository: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *args: str) -> str:
    """Run the script in the repository with the rows of its related_tests.toml, or the shipped rows in this one."""
    monkeypatch.chdir(repository)
    rules = [] if repository == ROOT else ["--rules", "related_tests.toml"]
    code = related_tests.main([*rules, *args])
    captured = capsys.readouterr()
    return f"exit status {code}\n{captured.out}{captured.err}"


@pytest.mark.parametrize("case", CASES)
def test_related_tests_select_the_diff(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mirrors and rows select the tests of a committed diff; targets that do not exist are left out."""
    spec = CASES[case]
    repository = _repository(tmp_path, spec.get("base", {}), spec["head"])
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD"))


@pytest.mark.parametrize("case", ENV_CASES)
def test_related_tests_print_the_environments_of_the_diff(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--envs prints each environment the fired rows ask for, once, with the rows that ask for it, and no tests."""
    repository = _repository(tmp_path, {}, ENV_CASES[case]["head"])
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", "--envs"))


ROW_PATH_CASES: dict[str, tuple[str, dict[str, str | None]]] = {
    "status-row": (
        "added-inputs",
        {"tests/data/new.json": "{}\n", "tests/data/b/new.json": "{}\n", "tests/data/old.json": '{"a": 1}\n'},
    ),
    "pattern-row": (
        "pattern-lines",
        {f"{SRC}/parser/other.py": "value = 2  # the regex\n", f"{SRC}/parser/_names.py": "value = 2\n"},
    ),
    "row-that-does-not-fire": ("added-inputs", {"tests/data/old.json": '{"a": 1}\n'}),
    "unknown-row": ("nobody", {"tests/data/new.json": "{}\n"}),
}
"""The row each case asks for with --paths-of, and the head's files."""


@pytest.mark.parametrize("case", ROW_PATH_CASES)
def test_related_tests_print_the_paths_of_a_row(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--paths-of prints the sorted changed paths that fire the row: its status and its pattern hold for each one."""
    row, head = ROW_PATH_CASES[case]
    repository = _repository(tmp_path, {}, head)
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", "--paths-of", row))


WORKING_TREES = {
    "tracked-and-untracked": {f"{SRC}/parser/jsonschema.py": "value = 3\n", "tests/data/new.json": "{}\n"},
    "untracked-with-a-pattern": {f"{SRC}/parser/new.py": "value = 1  # the regex\n"},
    "untracked-without-a-pattern": {f"{SRC}/parser/new.py": "value = 1\n"},
    "untracked-listed-module": {f"{SRC}/parser/listed.py": "value = 3\n"},
    "untracked-non-ascii-path": {"tests/data/\u00e9.json": "{}\n"},
    "untracked-test-module": {"tests/parser/test_new.py": TEST},
    "uncommitted-test-function": {"tests/test_guide.py": TEST.replace("pass\n", "assert True\n", 1)},
}


@pytest.mark.parametrize("case", WORKING_TREES)
def test_related_tests_read_the_working_tree_without_a_head(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without --head an uncommitted change and an untracked file, with its lines, count like a check before commit."""
    repository = _repository(tmp_path, {}, {})
    _write(repository, WORKING_TREES[case])
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base"))


@pytest.mark.parametrize("args", [("--base", "nobody"), ("--base", "base", "--head", "nobody")], ids=["base", "head"])
def test_related_tests_fail_when_git_fails(
    args: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A revision git cannot read ends the run with an error, never with an empty selection."""
    repository = _repository(tmp_path, {}, {f"{SRC}/parser/jsonschema.py": "value = 2\n"})
    assert_output(_select(repository, monkeypatch, capsys, *args))


def test_related_tests_need_a_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run without --base and without --check is refused."""
    repository = _repository(tmp_path, {}, {})
    monkeypatch.chdir(repository)
    with pytest.raises(SystemExit) as raised:
        related_tests.main([])
    assert_output(f"exit status {raised.value.code}\n{capsys.readouterr().err.splitlines()[-1].split(': ', 1)[1]}\n")


def test_related_tests_rows_of_the_repository_name_existing_targets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every row of scripts/related_tests.toml has an incident, a unique id and targets that exist."""
    assert_output(_select(ROOT, monkeypatch, capsys, "--check"))


def test_related_tests_check_reports_problem_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A row naming a missing file or function, a row without an incident and a repeated id fail the check."""
    repository = _repository(tmp_path, {}, {})
    rows = """
[[rule]]
id = "gone-file"
incident = "x"
paths = ["a"]
tests = ["tests/test_gone.py"]

[[rule]]
id = "gone-function"
incident = "x"
paths = ["a"]
tests = ["tests/test_guide.py::test_three"]

[[rule]]
id = "gone-function"
paths = ["a"]
tests = ["tests/test_guide.py::test_one"]
"""
    (repository / "related_tests.toml").write_text(rows, encoding="utf-8")
    assert_output(_select(repository, monkeypatch, capsys, "--check"))


def test_related_tests_rows_select_with_the_repository_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shipped rows fire on a workflow change, with the tests that exist in the repository."""
    repository = _repository(tmp_path, {}, {".github/workflows/test.yaml": "name: test\n"})
    (repository / "related_tests.toml").write_text((ROOT / "scripts/related_tests.toml").read_text("utf-8"), "utf-8")
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD"))


SHIPPED_ROW_FILES = {
    "docs-source-of-client-generation": (
        (),
        {
            "tests/data/expected/api_generation/client_generation/client_protocols[a].txt": "value = {}\n",
            "tests/test_build_docs_examples_script.py": TEST,
        },
    ),
    "platform-observations-of-the-test-modules": (
        ("--envs",),
        {
            "tests/data/expected/api_generation/client_runtime/client_runtime[a].txt": "value = {}\n",
            "tests/data/expected/model_codecs/wire_values/a.txt": "value = {}\n",
            "tests/data/expected/parser/openapi_scope/a.txt": "value = {}\n",
            "tests/data/expected/main/generation_api_contract/a.txt": "value = {}\n",
        },
    ),
}


@pytest.mark.parametrize("case", SHIPPED_ROW_FILES)
def test_related_tests_rows_follow_the_stored_outputs_where_they_live(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shipped rows read the folders the stored outputs of the docs and of the platform tests are in now."""
    args, files = SHIPPED_ROW_FILES[case]
    base = {name: text.replace("{}", "1") for name, text in files.items()}
    head = {name: text.replace("{}", "2") for name, text in files.items()}
    repository = _repository(tmp_path, base, head)
    (repository / "related_tests.toml").write_text((ROOT / "scripts/related_tests.toml").read_text("utf-8"), "utf-8")
    assert_output(_select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", *args))


def test_related_tests_check_reports_unknown_environments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An environment tox.ini does not define and is not a lane, a row with envs and no prs, and an empty row fail."""
    repository = _repository(tmp_path, {}, {})
    rows = """
[[rule]]
id = "known"
prs = [1]
incident = "x"
paths = ["a"]
envs = ["dispatch", "nightly-tier", "fix", "py311-nocov-parallel", "py312-parallel", "client-httpx2-max-e2e"]

[[rule]]
id = "unknown"
prs = [1]
incident = "x"
paths = ["a"]
envs = ["py313-parallel", "nightly", "client-httpx2-e2e", "py312-nocov"]

[[rule]]
id = "no-prs"
incident = "x"
paths = ["a"]
envs = ["dispatch"]

[[rule]]
id = "empty"
incident = "x"
paths = ["a"]
"""
    (repository / "related_tests.toml").write_text(rows, encoding="utf-8")
    assert_output(_select(repository, monkeypatch, capsys, "--check"))


def test_related_tests_rows_print_the_environments_of_the_repository_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shipped rows ask for the client, typing and payload environments, the nightly tier and the dispatch run.

    The payload-inputs row also names the added inputs of the payload suite.
    """
    base = {
        "tests/data/expected/main/generation_platform/MsgspecStruct.txt": "calls 273\n",
        "tests/data/expected/main/jsonschema/model.py": "value = 1\n",
        ".github/workflows/test.yaml": "python-version: 3.14\n",
        f"{SRC}/_runtime/client/transport.py": "value = 1\n",
    }
    head = {
        "tests/data/expected/main/generation_platform/MsgspecStruct.txt": "calls 265\n",
        "tests/data/expected/main/jsonschema/model.py": "value = 2\n",
        ".github/workflows/test.yaml": "python-version: 3.15\n",
        f"{SRC}/_runtime/client/transport.py": "value = 2\n",
        "tests/data/openapi/added.yaml": "openapi: 3.1.0\n",
        "tests/data/jsonschema/my dir/added.json": "{}\n",
    }
    repository = _repository(tmp_path, base, head)
    (repository / "related_tests.toml").write_text((ROOT / "scripts/related_tests.toml").read_text("utf-8"), "utf-8")
    envs = _select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", "--envs")
    inputs = _select(
        repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", "--paths-of", "payload-inputs"
    )
    assert_output(envs + inputs)


MAPPED = f"{SRC}/mapped.py"
LATER = f"{SRC}/later.py"
BROKEN = f"{SRC}/broken.py"
TYPED = "tests/api_generation/test_client_typing.py"
CODEC = "tests/test_codec.py"
SPACED = f"{SRC}/spaced.py"
SPACED_AT_MAP = "def spaced(value):\n    total = value\n\n    # Double it.\n    return total * 2\n"
"""A function whose body holds a blank and a comment line, the same at the map's commit and the base."""
CODEC_AT_MAP = (
    '# -*- coding: latin-1 -*-\n# caf\udce9\ndef test_kept() -> None:\n    assert "\udce9"\n\n\n'
    'def test_gone() -> None:\n    assert "\udce9"\n'
)
"""A Latin-1 test module (bytes not UTF-8 are written as they are), the same at the map's commit and the base."""
MAPPED_AT_MAP = '''"""Mapped."""

LIMIT = 1


def first(value):
    return value + LIMIT


@decorated
def second(value):
    total = value
    return total * 2
'''
MAPPED_AT_BASE = MAPPED_AT_MAP.replace("LIMIT = 1", "import os\n\nLIMIT = 1").replace("= value\n", "= value or 0\n")
"""The base moves every line of the map's commit down by two and rewrites the first line of `second`'s body."""
MAP_TESTS: dict[str, tuple[str, dict[str, list[int]], list[str], list[str]]] = {
    "tests/test_guide.py::test_one": ("", {MAPPED: [3, 6, 7, 10, 11]}, ["docs/data/a.json"], []),
    "tests/test_guide.py::test_two": ("", {MAPPED: [12, 13]}, ["docs/data/a.json"], []),
    "tests/parser/test_jsonschema.py::test_one": ("", {MAPPED: [13], LATER: [1], BROKEN: [1]}, [], []),
    "tests/parser/test_names.py::test_one": ("", {}, ["tests/data/mapped.json", "docs/data/a.json"], []),
    "tests/parser/test_names.py::test_two": ("", {}, [], ["tests/data/mapped"]),
    "tests/test_gone.py::test_old": ("", {}, ["tests/data/mapped.json"], []),
    "tests/test_guide.py::test_two[gone]": ("", {MAPPED: [13]}, [], []),
    f"{TYPED}::test_typed": ("typing-nocov-e2e", {MAPPED: [7]}, [], []),
    "tests/test_latin.py::test_old": ("", {MAPPED: [13]}, [], []),
    "tests/parser/test_names.py::TestChild::test_inherited": ("", {MAPPED: [13]}, [], []),
    "tests/parser/test_names.py::TestPlain::test_inherited": ("", {MAPPED: [13]}, [], []),
    "tests/parser/test_names.py::TestChild::TestInner::test_nested": ("", {MAPPED: [13]}, [], []),
    "tests/test_spaced.py::test_spaced": ("", {SPACED: [2, 5]}, [], []),
    f"{CODEC}::test_kept": ("", {CODEC: [4]}, [], []),
    f"{CODEC}::test_gone": ("", {CODEC: [8]}, [], []),
}
"""Each test of the map: the environment it needs, the lines it ran (map's numbering), its reads, its listings."""
MAP_CASES: dict[str, tuple[dict[str, str | None], int]] = {
    "line-in-a-body": ({MAPPED: MAPPED_AT_BASE.replace("value + LIMIT", "value - LIMIT")}, 2000),
    "header-of-a-function": ({MAPPED: MAPPED_AT_BASE.replace("second(value)", "second(value, extra=0)")}, 2000),
    "module-level-line": ({MAPPED: MAPPED_AT_BASE.replace("LIMIT = 1", "LIMIT = 2")}, 2000),
    "line-the-map-commit-wrote-otherwise": ({MAPPED: MAPPED_AT_BASE.replace("or 0", "or 1")}, 2000),
    "line-inserted-between-lines-no-statement-holds": (
        {SPACED: SPACED_AT_MAP.replace("\n\n    #", "\n\n    total += 1\n    #")},
        2000,
    ),
    "module-level-line-then-a-body-line": (
        {MAPPED: MAPPED_AT_BASE.replace("LIMIT = 1", "LIMIT = 2").replace("value + LIMIT", "value - LIMIT")},
        3,
    ),
    "file-the-base-lacks": ({LATER: "value = 2\n"}, 2000),
    "read-path": ({"tests/data/mapped.json": "[]\n"}, 2000),
    "added-path-in-a-listed-directory": ({"tests/data/mapped/new.json": "{}\n"}, 2000),
    "test-the-head-deleted": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/test_guide.py": "def test_one() -> None:\n    pass\n",
        },
        2000,
    ),
    "test-file-the-head-cannot-parse": (
        {MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"), "tests/test_guide.py": "def broken(:\n"},
        2000,
    ),
    "test-function-the-head-imports": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/test_guide.py": ("from tests.shared import test_one\nfrom tests.shared import other as test_two\n"),
        },
        2000,
    ),
    "test-class-the-head-imports": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/parser/test_names.py": "from tests.shared import TestChild\n\n\nclass TestPlain:\n    pass\n",
        },
        2000,
    ),
    "test-file-the-head-star-imports": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/test_guide.py": "from tests.shared import *\n",
        },
        2000,
    ),
    "changed-latin-1-test-file": ({CODEC: CODEC_AT_MAP.replace('"\udce9"', '"\udce8"', 1)}, 2000),
    "mapped-latin-1-test-file": (
        {CODEC: CODEC_AT_MAP.replace('"\udce9"', '"\udce8"', 1).replace("test_gone", "test_new")},
        2000,
    ),
    "test-file-the-head-cannot-decode": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/test_latin.py": "# caf\udce9\ndef test_old() -> None:\n    pass\n",
        },
        2000,
    ),
    "inherited-test-method": (
        {
            MAPPED: MAPPED_AT_BASE.replace("total * 2", "total * 3"),
            "tests/parser/test_names.py": TEST
            + "\n\nclass TestChild(Base):\n    pass\n\n\nclass TestPlain(object):\n    pass\n",
        },
        2000,
    ),
    "environment-test-the-head-deleted": (
        {MAPPED: MAPPED_AT_BASE.replace("value + LIMIT", "value - LIMIT"), TYPED: TEST},
        2000,
    ),
    "python-file-the-base-cannot-parse": ({BROKEN: "value = 2\n"}, 2000),
    "python-file-the-map-has-no-lines-for": ({f"{SRC}/parser/other.py": "value = 2\n"}, 2000),
    "capped-unit": ({"docs/data/a.json": "[]\n"}, 2),
}
"""The head's files of each case, and the cap."""


def _output(repository: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=repository, check=True, capture_output=True, text=True).stdout.strip()


def _mapped_repository(tmp_path: Path, head: dict[str, str | None]) -> Path:
    """Build a repository whose commits are the map's (`map`), the base (`base`) and the head."""
    files: dict[str, str | None] = {
        MAPPED: MAPPED_AT_MAP,
        LATER: "value = 1\n",
        BROKEN: "value = (\n",
        "tests/data/mapped.json": "{}\n",
        TYPED: "def test_typed() -> None:\n    pass\n",
        CODEC: CODEC_AT_MAP,
        SPACED: SPACED_AT_MAP,
        "tests/test_spaced.py": "def test_spaced() -> None:\n    pass\n",
    }
    repository = _repository(tmp_path, files, {MAPPED: MAPPED_AT_BASE, LATER: None})
    _git(repository, "tag", "map", "base")
    _git(repository, "tag", "-f", "base", "HEAD")
    _write(repository, head)
    _git(repository, "add", "-A")
    _git(repository, "commit", "-q", "--allow-empty", "-m", "head")
    return repository


def _write_map(path: Path, commit: str, built: str) -> None:
    """Write a dependency map of MAP_TESTS in the tables the script reads."""
    connection = sqlite3.connect(path)
    connection.executescript(related_tests.MAP_SCHEMA + related_tests.MAP_INDEXES)
    connection.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [("commit", commit), ("built", built), ("schema", related_tests.MAP_SCHEMA_VERSION)],
    )
    for test, (nodeid, (env, lines, reads, dirs)) in enumerate(MAP_TESTS.items(), start=1):
        connection.execute("INSERT INTO tests VALUES (?, ?, ?, 1.0)", (test, nodeid, env))
        for path_name, numbers in lines.items():
            lineset = connection.execute(
                "INSERT INTO linesets (path, lines) VALUES (?, ?)", (path_name, related_tests.encode_lines(numbers))
            ).lastrowid
            connection.execute("INSERT INTO test_lines VALUES (?, ?)", (test, lineset))
        connection.executemany("INSERT INTO reads VALUES (?, ?)", [(read, test) for read in reads])
        connection.executemany("INSERT INTO dirs VALUES (?, ?)", [(directory, test) for directory in dirs])
    connection.commit()
    connection.close()


@pytest.mark.parametrize("case", MAP_CASES)
def test_related_tests_map_adds_the_tests_that_ran_the_change(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--map adds the tests that ran the change: its lines, the paths it reads, the directories it lists.

    A changed body line selects the tests that ran its statement, a changed header or a body line no statement holds
    (around an insertion) the tests that ran the function's body, a module-level line or a line the map's commit wrote
    otherwise every test of the file, beside the units of the other changed lines; a changed path its readers, an
    added one the listers of its directory. A file the base or the map's commit cannot parse selects every test of the
    file. A test the head deleted is left out, its environment too; a method a class with a base may inherit is kept,
    and so is a class nested in one. An env-only test adds its environment, a unit selecting more than the cap is
    dropped and named.
    """
    head, cap = MAP_CASES[case]
    monkeypatch.setattr(related_tests, "MAP_CAP", cap)
    repository = _mapped_repository(tmp_path, head)
    _write_map(repository / "map.sqlite", _output(repository, "rev-parse", "map"), "2026-01-01T00:00Z")
    args = ("--base", "base", "--head", "HEAD", "--map", "map.sqlite")
    output = _select(repository, monkeypatch, capsys, *args) + _select(repository, monkeypatch, capsys, *args, "--envs")
    assert_output(output.replace(_output(repository, "rev-parse", "--short=12", "map"), "<map>"))


def _tamper(path: Path, statement: str) -> None:
    """Change a written map with one SQL statement."""
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(statement)


MAP_NOTE_CASES = [
    "fresh-map",
    "no-map",
    "unreadable-map",
    "unknown-commit",
    "other-schema",
    "older-table-layout",
    "built-not-a-time",
    "built-without-a-zone",
]


@pytest.mark.parametrize("case", MAP_NOTE_CASES)
def test_related_tests_map_notes_say_how_the_map_was_used(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A map of an ancestor of the base built within a week is not stale; a map that cannot be used says why.

    A missing or unreadable map, one built on a commit the repository lacks, one of another schema version, one whose
    tables are not the script's or whose build time is not a UTC time leaves the selection as it is.
    """
    repository = _mapped_repository(tmp_path, {MAPPED: MAPPED_AT_BASE.replace("value + LIMIT", "value - LIMIT")})
    built = {
        "built-not-a-time": "yesterday",
        "built-without-a-zone": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M"),
    }.get(case, datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"))
    commit = _output(repository, "rev-parse", "map")
    match case:
        case "fresh-map" | "built-not-a-time" | "built-without-a-zone":
            _write_map(repository / "map.sqlite", commit, built)
        case "other-schema":
            _write_map(repository / "map.sqlite", commit, built)
            _tamper(repository / "map.sqlite", "UPDATE meta SET value = 'older' WHERE key = 'schema'")
        case "older-table-layout":
            _write_map(repository / "map.sqlite", commit, built)
            _tamper(repository / "map.sqlite", "DROP TABLE reads")
        case "unreadable-map":
            (repository / "map.sqlite").write_text("no database\n", encoding="utf-8")
        case "unknown-commit":
            _write_map(repository / "map.sqlite", "0" * 40, built)
    output = _select(repository, monkeypatch, capsys, "--base", "base", "--head", "HEAD", "--map", "map.sqlite")
    assert_output(output.replace(commit[:12], "<map>").replace(built, "<built>"))


def test_related_tests_paths_of_a_row_never_open_the_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--paths-of prints the row's paths and nothing about a map, even one that cannot be read."""
    repository = _mapped_repository(tmp_path, {"docs/data/a.json": "[]\n"})
    (repository / "map.sqlite").write_text("no database\n", encoding="utf-8")
    args = ("--base", "base", "--head", "HEAD", "--paths-of", "docs-to-guide", "--map", "map.sqlite")
    assert_output(_select(repository, monkeypatch, capsys, *args))
