"""End-to-end tests of scripts/check_stored_builds.py on temporary git repositories.

Each repository stores Python outputs under `tests/data/expected` with the `.refs` sidecar of the test module that
compares them; the check imports and builds every unit (or the changed ones) and judges each refusal.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

from scripts import check_stored_builds
from tests.capabilities import needs
from tests.units import REFS_HEADER

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = needs("posix")

NEEDS_TYPE_STATEMENT = needs("type-statements")
GIT = ["git", "-c", "user.name=CI", "-c", "user.email=ci@example.com", "-c", "commit.gpgsign=false"]
EXPECTED = "tests/data/expected/models"
OPTION_TABLE = 'OPTIONS = ("--use-tagged-unions",)\n'
PRESETS = 'from typing import Literal\n\nPresetName = Literal["standard-20261206"]\n'
TEST_MODULE = '''\
"""Stored outputs of the models."""

import pytest

CASES = [pytest.param("a", marks=pytest.mark.filterwarnings("ignore:the union stays untagged"))]


@pytest.mark.parametrize("case", CASES)
def test_models(case):
    """Store every model."""
    run(case, "--custom-base custom_bases.Base", transform=None)
    run(case, "jsonschema", "base_paths.json", f"mapped_{case}_models")


def test_plain():
    run()
'''

HEKI_SHAPES = {
    "du_overlap": (
        "import",
        "TypeError",
        """
        from typing import Literal, Union
        from pydantic import BaseModel, Field

        class Ant(BaseModel):
            kind: Literal["ant", "bug"]

        class Bee(BaseModel):
            kind: Literal["bee", "bug"]

        class Insect(BaseModel):
            insect: Union[Ant, Bee] = Field(discriminator="kind")
        """,
    ),
    "du_enum_tag": (
        "import",
        "PydanticUserError",
        """
        from enum import Enum
        from typing import Literal, Union
        from pydantic import BaseModel, Field

        class Kind(Enum):
            A = "a"

        class Alpha(BaseModel):
            kind: Kind

        class Beta(BaseModel):
            kind: Literal["b"]

        class Holder(BaseModel):
            item: Union[Alpha, Beta] = Field(discriminator="kind")
        """,
    ),
    "ms_untagged_two": (
        "alias",
        "TypeError",
        """
        from typing import Union
        import msgspec

        class Rock(msgspec.Struct):
            x: int

        class Leaf(msgspec.Struct):
            y: int

        Thing = Union[Rock, Leaf]
        """,
    ),
    "constraint_msgspec_struct": (
        "model",
        "TypeError",
        """
        from typing import Annotated
        import msgspec

        class Spot(msgspec.Struct):
            x: int

        class Plot(msgspec.Struct):
            spots: list[Annotated[Spot, msgspec.Meta(ge=5)]]
        """,
    ),
    "enum_int_str": (
        "import",
        "ValueError",
        """
        from enum import IntEnum

        class Status(IntEnum):
            ON = 1
            BAD = "bad"
        """,
    ),
    "layout_two_structs": (
        "import",
        "TypeError",
        """
        import msgspec

        class Jay(msgspec.Struct):
            j: int = 0

        class Kay(msgspec.Struct):
            k: int = 0

        class Payload(Jay, Kay):
            pass
        """,
    ),
    "order_required_after_default": (
        "import",
        "TypeError",
        """
        from dataclasses import dataclass

        @dataclass
        class Point:
            x: int = 0
            y: int
        """,
    ),
    "schema_arbitrary": (
        "import",
        "PydanticSchemaGenerationError",
        """
        from pydantic import BaseModel

        class Thing:
            pass

        class Holder(BaseModel):
            thing: Thing
        """,
    ),
    "struct_tag_field_collides": (
        "import",
        "ValueError",
        """
        import msgspec

        class Model(msgspec.Struct):
            k: str

        class Tagged(Model, tag_field="k", tag="m1"):
            pass
        """,
    ),
    "typeddict_undefined_member": (
        "adapter",
        "PydanticUndefinedAnnotation",
        """
        from typing import TypedDict

        class Row(TypedDict):
            thing: "Missing"
        """,
    ),
    "model_undefined_name": (
        "model",
        "PydanticUndefinedAnnotation",
        """
        from pydantic import BaseModel

        class Pet(BaseModel):
            owner: "Missing"
        """,
    ),
    "dataclass_undefined_name": (
        "model",
        "PydanticUndefinedAnnotation",
        """
        from pydantic.dataclasses import dataclass

        @dataclass
        class Pet:
            owner: "Missing"
        """,
    ),
    "alias_written_as_string": (
        "alias",
        "TypeError",
        """
        from typing import TypeAlias, Union
        from msgspec import UNSET, Struct, UnsetType

        Model: TypeAlias = "Event"

        class Event(Struct):
            parent: Union["Event", UnsetType] = UNSET
        """,
    ),
    "alias_undefined_name": (
        "alias",
        "PydanticUndefinedAnnotation",
        """
        from typing import Union
        from pydantic import BaseModel

        class Pet(BaseModel):
            name: str

        Pets = Union["Pet", "Missing"]
        """,
    ),
}
OK_CONTROLS = {
    "du_ok": """
        from typing import Annotated, Literal, Optional, Union
        from pydantic import BaseModel, Field

        class Cat(BaseModel):
            kind: Literal["cat"]

        class Dog(BaseModel):
            kind: Literal["dog"] = "dog"

        class Pet(BaseModel):
            pet: Union[Cat, Dog] = Field(discriminator="kind")
            maybe: Optional[Annotated[Union[Cat, Dog], Field(discriminator="kind")]] = None
        """,
    "schema_ok": """
        from datetime import date
        from pydantic import BaseModel, ConfigDict
        from pydantic.dataclasses import dataclass

        @dataclass
        class Box:
            size: int

        class Thing:
            pass

        class Known(BaseModel):
            when: date

        class Allowed(BaseModel):
            model_config = ConfigDict(arbitrary_types_allowed=True)
            thing: Thing
        """,
    "struct_ok": """
        import msgspec

        class Base(msgspec.Struct, tag_field="kind"):
            name: str

        class Leaf(Base, tag="leaf"):
            pass

        class Renamed(msgspec.Struct, rename="camel"):
            first_name: str
        """,
    "order_ok": """
        from dataclasses import dataclass
        from typing import TypedDict

        @dataclass
        class Point:
            x: int
            y: int = 0

        @dataclass(kw_only=True)
        class Named:
            label: str = ""
            size: int

        class Row(TypedDict):
            point: Point

        ORIGIN_X, ORIGIN_Y = 0, 0
        """,
    "msgspec_forward_alias": """
        from typing import Union
        import msgspec

        class Sun(msgspec.Struct, tag="sun"):
            hot: bool

        class Moon(msgspec.Struct, tag="moon"):
            full: bool

        Sky = Union["Sun", "Moon"]
        Pair = tuple[Sun, Sun]
        """,
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _refs(sections: dict[str, list[str]]) -> str:
    return REFS_HEADER + "".join(
        f"[{test}]\n" + "".join(f"{line}\n" for line in lines) for test, lines in sections.items()
    )


def _repo(tmp_path: Path, units: dict[str, str], sections: dict[str, list[str]] | None = None) -> Path:
    """Return a committed repository storing `units` (label -> text) for `test_models[a]`, or as `sections` say."""
    repo = tmp_path / "repo"
    files = {f"{EXPECTED}/{label}": textwrap.dedent(text).lstrip() for label, text in units.items()}
    sections = sections or {
        "test_models": sorted(f"a\tmodels/{label}" for label in units if not label.endswith("/x.py"))
    }
    _write(
        repo,
        files
        | {
            "tests/test_models.py": TEST_MODULE,
            "tests/test_models.refs": _refs(sections),
            "uv.lock": "version = 1\n",
            "src/datamodel_code_generator/_option_table.py": OPTION_TABLE,
            "src/datamodel_code_generator/preset_names.py": PRESETS,
        },
    )
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _check(
    repo: Path, capsys: pytest.CaptureFixture[str], *args: str
) -> tuple[int, str, dict[tuple[str, str], list[str]]]:
    """Run the check; return its exit code, its summary and the report rows by (unit file, object)."""
    report = repo.parent / "report.tsv"
    code = check_stored_builds.main([*(args or ("--all",)), "--workers", "2", "--report", str(report)], repo=repo)
    rows = {}
    for line in report.read_text(encoding="utf-8").splitlines():
        storage, *columns = line.split("\t")
        rows[storage.removeprefix("models/"), columns[3]] = columns
    return code, capsys.readouterr().out, rows


@pytest.fixture(scope="module")
def heki_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[int, dict[tuple[str, str], list[str]], str]:
    repo = _repo(
        tmp_path_factory.mktemp("heki"),
        {f"{name}.py": text for name, (_, _, text) in HEKI_SHAPES.items()}
        | {f"{name}.py": text for name, text in OK_CONTROLS.items()},
    )
    report = repo.parent / "report.tsv"
    code = check_stored_builds.main(["--all", "--workers", "4", "--report", str(report)], repo=repo)
    rows = {}
    for line in report.read_text(encoding="utf-8").splitlines():
        storage, *columns = line.split("\t")
        rows[storage.removeprefix("models/").removesuffix(".py"), columns[2]] = columns
    return code, rows, report.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(HEKI_SHAPES))
@pytest.mark.allow_direct_assert(
    "each shape's verdict is the check's contract and is compared with the table of shapes in this module"
)
def test_reports_each_heki_shape(name: str, heki_run: tuple[int, dict[tuple[str, str], list[str]], str]) -> None:
    """Each heki shape the libraries refuse fails at its stage with the library's own exception, unexempted."""
    code, rows, _ = heki_run
    stage, error, _ = HEKI_SHAPES[name]
    assert code == 1
    found = [columns for (unit, _), columns in rows.items() if unit == name]
    assert [(columns[0], columns[2], columns[4]) for columns in found] == [("unexempted", stage, error)]


@pytest.mark.parametrize("name", sorted(OK_CONTROLS))
@pytest.mark.allow_direct_assert("a control has no row, which no stored output can say")
def test_ok_controls_pass(name: str, heki_run: tuple[int, dict[tuple[str, str], list[str]], str]) -> None:
    """The controls build: no row names them."""
    _, rows, _ = heki_run
    assert not [key for key in rows if key[0] == name]


@pytest.mark.allow_direct_assert(
    "the exit code and the failing object of a run on a temporary repository are the contract"
)
def test_values_find_an_every_value_constraint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A length constraint on an int builds, and every value it reaches raises: the value tier fails the model."""
    repo = _repo(
        tmp_path,
        {
            "length_on_int.py": """
            from typing import Optional
            from pydantic import BaseModel, Field

            class Count(BaseModel):
                n: Optional[int] = Field(None, min_length=1)
            """,
            "fine.py": """
            from pydantic import BaseModel, Field

            class Fine(BaseModel):
                n: int = Field(ge=0)
                s: str = Field(max_length=3)
            """,
        },
    )
    code, out, rows = _check(repo, capsys, "--all", "--values")
    assert code == 1
    assert list(rows) == [("length_on_int.py", "model:Count")]
    assert rows["length_on_int.py", "model:Count"][1:5] == ["-", "value", "model:Count", "TypeError"]
    assert "2 units checked (2 with values)" in out


@pytest.mark.allow_direct_assert("the verdict of each quote is compared with the table of quotes in the test")
def test_exempt_on_purpose_needs_quote(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An on-purpose line exempts its objects only when its quote is in the test's texts; else it is a problem."""
    repo = _repo(
        tmp_path,
        {
            "untagged.py": HEKI_SHAPES["ms_untagged_two"][2],
            "untagged.warnings.txt": "UserWarning: msgspec cannot decode   the union Thing\n",
        },
    )
    quotes = {
        "the union stays untagged": 0,
        "msgspec cannot decode the union Thing": 0,
        "Store every model.": 0,
        "Stored outputs of the models.": 0,
        "a quote nobody wrote": 1,
    }
    for quote, expected in quotes.items():
        _write(repo, {check_stored_builds.EXEMPTIONS: _line("on-purpose", ["model:Thing"], quote=quote)})
        code, out, rows = _check(repo, capsys)
        assert (code, rows["untagged.py", "model:Thing"][0]) == (
            (0, "on-purpose") if expected == 0 else (1, "unexempted")
        ), quote
        assert ("is in none of its texts" in out) is bool(expected)


def _line(kind: str, objects: list[str], **keys: str) -> str:
    fields = {"test": "tests/test_models.py::test_models", "kind": kind, "reason": "r"} | keys
    return (
        "[[exempt]]\n"
        + "".join(f'{key} = "{value}"\n' for key, value in fields.items())
        + f"objects = {objects!r}\n".replace("'", '"')
    )


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        (_line("upstream", ["model:Thing"]), "a upstream line needs 'version'"),
        (_line("upstream", ["model:Thing"], version="pydantic"), "is not '<library> <version>'"),
        (_line("upstream", ["model:Thing"], version="msgspec 0.22.0"), None),
        (_line("bug", ["model:Thing"], issue="7869"), None),
        (_line("bug", ["model:Thing"], issue="soon"), "is not an issue number"),
        (_line("legacy", ["model:Thing"]), "names the 'option' or 'preset'"),
        (_line("legacy", ["model:Thing"], option="--use-tagged-unions"), None),
        (_line("legacy", ["model:Thing"], option="--use-nothing"), "is not an option of the generator"),
        (_line("legacy", ["model:Thing"], preset="standard-20261206"), None),
        (_line("legacy", ["model:Thing"], preset="standard-19990101"), "is not a preset of the generator"),
        (_line("env", ["model:Thing"]), None),
        (_line("env", ["model:Thing"], test="tests/test_models.py::test_gone"), "no test function"),
        (_line("env", ["model:Thing"], test="tests/test_gone.py::test_models"), "no test function"),
        (_line("wish", ["model:Thing"]), "kind 'wish' is none of"),
        (_line("env", ["model:Thing"], note="x"), "unknown key 'note'"),
        (_line("env", []), "needs 'objects'"),
    ],
)
@pytest.mark.allow_direct_assert("the problem each table line names is compared with the parameter")
def test_upstream_entry_needs_version(
    line: str, problem: str | None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each kind needs its fact: upstream a library version, bug an issue, legacy a real option or preset."""
    repo = _repo(tmp_path, {"untagged.py": HEKI_SHAPES["ms_untagged_two"][2]})
    _write(repo, {check_stored_builds.EXEMPTIONS: line})
    code, out, _ = _check(repo, capsys)
    assert code == (1 if problem else 0)
    assert (problem or "PROBLEM") in out if problem else "PROBLEM" not in out


@pytest.mark.allow_direct_assert("the verdicts of a run on a temporary repository are the contract")
def test_second_failure_in_exempted_unit_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A line covers the objects it names: a second refusal in the same unit still fails."""
    repo = _repo(
        tmp_path,
        {
            "two.py": """
            from typing import Annotated, Union
            import msgspec

            class Rock(msgspec.Struct):
                x: int

            class Leaf(msgspec.Struct):
                y: int

            class Plot(msgspec.Struct):
                spots: list[Annotated[Rock, msgspec.Meta(ge=5)]]

            Thing = Union[Rock, Leaf]
            """,
        },
    )
    _write(repo, {check_stored_builds.EXEMPTIONS: _line("bug", ["model:Thing"], issue="#7869")})
    code, out, rows = _check(repo, capsys)
    assert code == 1
    assert {key: columns[0] for key, columns in rows.items()} == {
        ("two.py", "model:Plot"): "unexempted",
        ("two.py", "model:Thing"): "bug",
    }
    assert "FAIL models/two.py model:Plot [model] TypeError" in out


@pytest.mark.allow_direct_assert("the units a run selects are the contract, compared with the case")
def test_changed_only_selection(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """With a base, an unchanged failing unit is not run; a changed or added one is."""
    repo = _repo(tmp_path, {"old.py": HEKI_SHAPES["enum_int_str"][2], "kept.py": "VALUE = 1\n"})
    _git(repo, "checkout", "-q", "-b", "change")
    _write(repo, {f"{EXPECTED}/kept.py": "VALUE = 2\n"})
    code, out, rows = _check(repo, capsys, "--base", "main")
    assert (code, rows) == (0, {})
    assert "1 units checked (0 with values)" in out
    _write(repo, {f"{EXPECTED}/kept.py": textwrap.dedent(HEKI_SHAPES["enum_int_str"][2])})
    code, out, rows = _check(repo, capsys, "--base", "main", "--values")
    assert (code, list(rows)) == (1, [("kept.py", "model")])
    assert "1 units checked (1 with values)" in out


@pytest.mark.allow_direct_assert("the units a run selects are the contract, compared with the case")
def test_lock_change_runs_all(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A change of uv.lock builds every unit, and draws values only for the changed ones."""
    repo = _repo(tmp_path, {"old.py": HEKI_SHAPES["enum_int_str"][2], "kept.py": "VALUE = 1\n"})
    _write(repo, {"uv.lock": "version = 2\n"})
    code, out, rows = _check(repo, capsys, "--base", "main", "--values")
    assert (code, list(rows)) == (1, [("old.py", "model")])
    assert "2 units checked (0 with values)" in out


@pytest.mark.parametrize(
    "item",
    [
        'Item = TypeAliasType("Item", Thing)',
        pytest.param("type Item = Thing", marks=NEEDS_TYPE_STATEMENT),
    ],
)
@pytest.mark.allow_direct_assert("the failing object of a run on a temporary repository is the contract")
def test_alias_of_arbitrary_class_retried_with_config(
    item: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A bare alias builds with arbitrary types and the Python regex engine, as a user validating it alone sets them.

    A pattern no engine compiles still fails.
    """
    repo = _repo(
        tmp_path,
        {
            "aliases.py": """
            from typing import Annotated, Optional
            from pydantic import BaseModel, ConfigDict, StringConstraints
            from typing_extensions import TypeAliasType

            class Thing:
                pass

            ITEM
            Items = list[Item]
            Look = Annotated[str, StringConstraints(pattern=r"^(?=a)\\w+$")]
            Bare = TypeAliasType("Bare", Thing)
            Lonely = TypeAliasType("Lonely", Annotated[str, StringConstraints(pattern=r"^(?=b)\\w+$")])
            Reversed = TypeAliasType("Reversed", Annotated[str, StringConstraints(pattern=r"[z-a]")])

            class Holder(BaseModel):
                model_config = ConfigDict(arbitrary_types_allowed=True, regex_engine="python-re")
                items: Optional["Items"] = None
                look: Look = "a"
            """.replace("ITEM", item),
        },
    )
    code, _out, rows = _check(repo, capsys)
    assert code == 1
    assert list(rows) == [("aliases.py", "model:Reversed")]
    assert rows["aliases.py", "model:Reversed"][1:5] == ["-", "alias", "model:Reversed", "SchemaError"]


@pytest.mark.allow_direct_assert("the failing objects of a run on a temporary repository are the contract")
def test_alias_of_msgspec_output_built_with_msgspec(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An alias of msgspec output builds with msgspec: one naming a `Meta` constraint, one of an alias-only module."""
    repo = _repo(
        tmp_path,
        {
            "tree/__init__.py": "",
            "tree/a/__init__.py": "",
            "tree/a/aliases.py": """
            from typing import TypeAlias

            from tree.b.types import Code

            Codes: TypeAlias = list[Code]
            """,
            "tree/b/__init__.py": "",
            "tree/b/plain.py": "from typing import TypeAlias\n\nValues: TypeAlias = list[str | bytes]\n",
            "tree/b/types.py": """
            from typing import Annotated, TypeAlias

            from msgspec import Meta

            Code: TypeAlias = Annotated[str | bytes, Meta(description="a code")]
            """,
        },
        {"test_models": ["a\tmodels/tree/"]},
    )
    code, _out, rows = _check(repo, capsys)
    assert code == 1
    assert {key[1]: columns[4] for key, columns in rows.items()} == {
        "tree.a.aliases:Codes": "TypeError",
        "tree.b.plain:Values": "TypeError",
        "tree.b.types:Code": "TypeError",
    }
    assert all("more than one str-like type" in columns[5] for columns in rows.values())


@pytest.mark.allow_direct_assert("the verdict of a run on a temporary repository is the contract")
def test_draw_budget_not_a_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An object whose draws outrun the budget is reported as not drawn, and the check passes."""
    repo = _repo(
        tmp_path,
        {"slow.py": "from pydantic import BaseModel\n\nclass Deep(BaseModel):\n    a: list[dict[str, list[int]]]\n"},
    )
    code, out, rows = _check(repo, capsys, "--all", "--values", "--draw-budget", "0.000001")
    assert (code, list(rows)) == (0, [("slow.py", "model:Deep")])
    assert rows["slow.py", "model:Deep"][0] == "not-drawn"
    assert "not-drawn: 1 objects" in out


@pytest.mark.allow_direct_assert("the verdicts of a run on a temporary repository are the contract")
def test_child_crash_and_timeout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A unit that kills its process or hangs fails as a whole; the other units still build."""
    repo = _repo(
        tmp_path,
        {
            "crash.py": "import os\nimport signal\n\nos.kill(os.getpid(), signal.SIGKILL)\n",
            "hang.py": "import time\n\ntime.sleep(60)\n",
            "fine.py": "VALUE = 1\n",
        },
    )
    _write(repo, {check_stored_builds.EXEMPTIONS: _line("env", ["<unit>"], params="b")})
    code, _out, rows = _check(repo, capsys, "--all", "--timeout", "3")
    assert code == 1
    assert {key: columns[2:5] for key, columns in rows.items()} == {
        ("crash.py", "<unit>"): ["crash", "<unit>", "Crash"],
        ("hang.py", "<unit>"): ["timeout", "<unit>", "Timeout"],
    }


TIMEOUT_LINES = """\
[[timeout]]
test = "tests/test_models.py::test_models"
seconds = 10
reason = "r"

[[timeout]]
test = "tests/test_models.py::test_gone"
seconds = "long"
why = "r"
"""


@pytest.mark.allow_direct_assert("the verdicts and problems of a run on a temporary repository are the contract")
def test_timeout_line_gives_a_unit_more_time(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A `[[timeout]]` line gives the units of its test item the seconds it names; other units keep the run's."""
    sleep = "import time\n\ntime.sleep(2)\n"
    repo = _repo(
        tmp_path,
        {"slow.py": sleep, "slower.py": sleep},
        {"test_models": ["a\tmodels/slow.py"], "test_plain": ["\tmodels/slower.py"]},
    )
    _write(repo, {check_stored_builds.EXEMPTIONS: TIMEOUT_LINES})
    code, out, rows = _check(repo, capsys, "--all", "--timeout", "1")
    assert code == 1
    assert {key: columns[2:5] for key, columns in rows.items()} == {
        ("slower.py", "<unit>"): ["timeout", "<unit>", "Timeout"],
    }
    assert [line for line in out.splitlines() if line.startswith("PROBLEM")] == [
        f"PROBLEM {check_stored_builds.EXEMPTIONS} [[timeout]] #2: {problem}"
        for problem in (
            "unknown key 'why'",
            "needs 'reason'",
            "seconds 'long' is not a number of seconds",
            "no test function tests/test_models.py::test_gone",
        )
    ]


@pytest.mark.allow_direct_assert("the verdicts of a run on a temporary repository are the contract")
def test_tree_with_relative_imports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A stored package imports itself; parts of a run stored apart and test-supplied modules are derived exemptions.

    A module counts as test-supplied where the test's strings, a format string of the test or an input file the test
    names holds its name; an input the test does not name, under a format folder the test names, does not count.
    """
    repo = _repo(
        tmp_path,
        {
            "run[a].models/__init__.py": "from .pets import Pet\n",
            "run[a].models/pets.py": "from pydantic import BaseModel\n\nclass Pet(BaseModel):\n    name: str\n",
            "run[a].bindings/__init__.py": "from models import Pet\n",
            "run[a].models/py.typed": "",
            "plain-tree/__init__.py": "from .a import A\n",
            "plain-tree/a.py": "A = 1\n",
            "run[a].client.py": "from .bindings import Pet\n",
            "custom.py": "from custom_bases import Base\n",
            "from_input.py": "from input_bases import Base\n",
            "formatted.py": "from mapped_a_models import Base\n",
            "other_missing.py": "from not_supplied import Base\n",
            "excerpt.py": "X0: int\n    x: X0\n",
            "broken.py": "class A(\n",
            "glued/__init__.py": "from .a import A\n",
            "glued/a.py": "from __future__ import annotations\nfrom __future__ import annotations\nA = (\n",
            "refused/__init__.py": "from .a import A\n",
            "refused/a.py": "import os\n\nA = int(os.sep)\n",
        },
        {
            "test_models": [
                "a\tmodels/custom.py",
                "a\tmodels/excerpt.py",
                "a\tmodels/formatted.py",
                "a\tmodels/from_input.py",
                "a\tmodels/glued/",
                "a\tmodels/other_missing.py",
                "a\tmodels/refused/",
                "a\tmodels/plain-tree/",
                "a\tmodels/run[a].bindings/",
                "a\tmodels/run[a].client.py",
                "a\tmodels/run[a].models/",
            ],
            "test_plain": ["\tmodels/broken.py"],
        },
    )
    _write(
        repo,
        {
            "tests/data/jsonschema/cases/base_paths.json": '{"customBasePath": "input_bases.Base"}\n',
            "tests/data/jsonschema/unnamed.json": '{"customBasePath": "not_supplied.Base"}\n',
        },
    )
    code, out, rows = _check(repo, capsys)
    assert code == 1
    assert {key: columns[0] for key, columns in rows.items()} == {
        ("broken.py", "model"): "unexempted",
        ("custom.py", "model"): "test-supplied",
        ("formatted.py", "model"): "test-supplied",
        ("from_input.py", "model"): "test-supplied",
        ("excerpt.py", "model"): "excerpt",
        ("glued/", "glued.a"): "fragment",
        ("refused/", "refused.a"): "unexempted",
        ("other_missing.py", "model"): "unexempted",
        ("run[a].bindings/", "bindings"): "fragment",
        ("run[a].client.py", "model"): "fragment",
    }
    assert "  fragment: 3 units, 3 objects" in out


TARGET_MODULE = '''\
"""Stored outputs written for a target Python, or with modules a helper or a support module names."""

import pytest

from tests.support.inputs import package_name


def _bases():
    return "helper_bases.Base"


@pytest.mark.parametrize("version", [pytest.param("3.11", id="old"), pytest.param("3.99", id="new")])
def test_target(version):
    run("--target-python-version", version)


def test_target_written():
    run("--target-python-version", "3.99")


def test_helped():
    run(_bases(), package_name("pets"))
'''
SUPPORT_MODULE = """\
def package_name(name):
    return f"plan_{name}", "supplied_by_support"
"""


@pytest.mark.allow_direct_assert("the verdicts of a run on a temporary repository are the contract")
def test_derived_target_support_and_run_parts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A newer target, a module a helper or a support module names, and the parts of a run are derived exemptions.

    The target is the version of the item's case, else the test's own; a name missing from a module that imports
    something, and a module no string names, stay unexempted.
    """
    missing = "from nowhere_module import Base\n"
    repo = _repo(
        tmp_path,
        {
            "target_old.py": missing,
            "target_new.py": missing,
            "target_written.py": "class A(int, x=1):\n    pass\n",
            "helper.py": "from helper_bases import Base\n",
            "support.py": "from supplied_by_support import Base\n",
            "plan.py": "from plan_pets_models import Base\n",
            "unnamed.py": missing,
            "beyond/__init__.py": "from ..base import Base\n",
            "body.py": "class A(BaseModel):\n    x: int\n",
            "imported.py": "import pydantic\n\nclass A(BaseModel):\n    x: int\n",
            "stdout.py": "from __future__ import annotations\n\nX = 1\n\nfrom __future__ import annotations\n",
        },
        {
            "test_target": ["old\tmodels/target_old.py", "new\tmodels/target_new.py"],
            "test_target_written": ["\tmodels/target_written.py"],
            "test_helped": [
                f"\tmodels/{label}"
                for label in (
                    *("helper.py", "support.py", "plan.py", "unnamed.py"),
                    *("beyond/", "body.py", "imported.py", "stdout.py"),
                )
            ],
        },
    )
    _write(repo, {"tests/test_models.py": TARGET_MODULE, "tests/support/inputs.py": SUPPORT_MODULE})
    _git(repo, "commit", "-q", "-am", "target")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "support")
    code, out, rows = _check(repo, capsys)
    assert code == 1
    assert {key[0]: columns[0] for key, columns in rows.items()} == {
        "target_old.py": "unexempted",
        "target_new.py": "newer-target",
        "target_written.py": "newer-target",
        "helper.py": "test-supplied",
        "support.py": "test-supplied",
        "plan.py": "test-supplied",
        "unnamed.py": "unexempted",
        "beyond/": "fragment",
        "body.py": "fragment",
        "imported.py": "unexempted",
        "stdout.py": "fragment",
    }
    assert "  newer-target: 2 units, 2 objects" in out


READS_MODULE = '''\
"""Inputs a test reads."""

from pathlib import Path
from typing import TYPE_CHECKING

from tests.support.absent import helper

if TYPE_CHECKING:
    from collections.abc import Iterator

CASES_PATH = Path(__file__).parent / "model_cases"


def test_reads():
    run("--additional-imports", "textwrap.NoSuchName", "chain_cases.json", sorted(CASES_PATH.glob("*.toml")))
'''


@pytest.mark.allow_direct_assert("the verdict of a run on a temporary repository is the contract")
def test_derived_from_case_files_and_named_modules(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A module the test names but which lacks the imported name, a case file and an input an input names supply it.

    A module no string names, and one only a case folder the test module does not name holds, stay unexempted.
    """
    repo = _repo(
        tmp_path,
        {
            "holder.py": "from textwrap import NoSuchName\n",
            "unnamed_holder.py": "from email import NoSuchName\n",
            "cased.py": "from case_named_pkg import Base\n",
            "chained.py": "from chained_base import Base\n",
            "unread.py": "from unread_pkg import Base\n",
        },
        {"test_reads": [f"\tmodels/{name}.py" for name in ("holder", "unnamed_holder", "cased", "chained", "unread")]},
    )
    _write(
        repo,
        {
            "tests/test_models.py": READS_MODULE,
            "tests/model_cases/a.toml": 'base-class-map = "case_named_pkg.Base"\n',
            "tests/other_cases/b.toml": 'base-class-map = "unread_pkg.Base"\n',
            "tests/data/chain/chain_cases.json": '{"pyproject": "chain.toml"}\n',
            "tests/data/chain/chain.toml": 'base-class-map = "chain_map.json"\n',
            "tests/data/chain/chain_map.json": '{"X": "chained_base.Base"}\n',
        },
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "reads")
    code, _out, rows = _check(repo, capsys)
    assert code == 1
    assert {key[0]: columns[0] for key, columns in rows.items()} == {
        "holder.py": "test-supplied",
        "unnamed_holder.py": "unexempted",
        "cased.py": "test-supplied",
        "chained.py": "test-supplied",
        "unread.py": "unexempted",
    }


WRITTEN_MODULE = """\
\"\"\"Outputs that carry text the test supplies.\"\"\"


def test_written():
    run(
        "--custom-file-header",
        "# Shared header\\nVALUE = 1 / 0",
        "--class-decorators",
        '@functools.lru_cache(maxsize="many")',
        "header_lines.txt",
        "generated",
    )
"""


@pytest.mark.allow_direct_assert("the verdicts and places of a run on a temporary repository are the contract")
def test_failure_on_a_line_the_test_wrote(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A failure raised on a line of a test's string or input, or in the test data, is one the test supplies.

    The forms: a custom file header line, a class decorator, a line of an input the test reads, and validator code
    under `tests/data/python` the unit calls. A line that only holds a string the test writes, and an import error
    that names no module, stay unexempted.
    """
    repo = _repo(
        tmp_path,
        {
            "header.py": "# Shared header\nVALUE = 1 / 0\n",
            "decorated.py": 'import functools\n\n\n@functools.lru_cache(maxsize="many")\ndef build(): ...\n',
            "filed.py": "VALUE = int('from a file')\n",
            "data.py": "from tests.data.python.validator_collision_first import plain\n\nVALUE = plain(None)\n",
            "generated.py": "VALUE = int('generated')\n",
            "raised.py": "raise ImportError('not a missing module')\n",
        },
        {
            "test_written": [
                f"\tmodels/{name}.py" for name in ("header", "decorated", "filed", "data", "generated", "raised")
            ]
        },
    )
    _write(
        repo,
        {
            "tests/test_models.py": WRITTEN_MODULE,
            "tests/data/jsonschema/header_lines.txt": "# From a file\nVALUE = int('from a file')\n",
        },
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "written")
    code, _out, rows = _check(repo, capsys)
    assert code == 1
    assert {key[0]: (columns[0], columns[-1]) for key, columns in rows.items()} == {
        "header.py": ("test-supplied", "model.py:2"),
        "decorated.py": ("test-supplied", "model.py:4"),
        "filed.py": ("test-supplied", "model.py:1"),
        "data.py": ("test-supplied", "tests/data/python/validator_collision_first.py:9"),
        "generated.py": ("unexempted", "model.py:1"),
        "raised.py": ("unexempted", "model.py:1"),
    }


@pytest.mark.allow_direct_assert("the summary line of a run on a temporary repository is the contract")
def test_module_printing_to_stdout(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A unit that prints while it is imported changes neither the result nor the summary."""
    repo = _repo(
        tmp_path, {"loud.py": 'import sys\n\nprint("{not json")\nprint("noise", file=sys.stderr)\nVALUE = 1\n'}
    )
    code = check_stored_builds.main(["--all", "--workers", "1"], repo=repo)
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("stored builds: 1 units checked (0 with values), 1 build, 0 with a refusal\n")


@pytest.mark.parametrize(
    ("source", "names"),
    [
        pytest.param("type A = int\n", ["A"], marks=NEEDS_TYPE_STATEMENT),
        ("from typing import TypeAlias\nB: TypeAlias = int | str\n", ["B"]),
        ("import typing\nC: typing.TypeAlias = list[int]\n", ["C"]),
        ("from typing import Union\nD = Union[int, str]\n", ["D"]),
        ("E = int | None\n", ["E"]),
        ('F = TypeAliasType("F", int)\n', ["F"]),
        ('G = typing_extensions.TypeAliasType("G", int)\n', ["G"]),
        ("H = int\n", []),
        ('__all__ = ["A"]\n', []),
        ("__all__ = list[str]\n", []),
        ("x: int = 1\n", []),
        ("x: TypeAlias\n", []),
        ("a, b = list[int], int\n", []),
        ('T = TypeVar("T")\n', []),
        ("class A:\n    B = list[int]\n", []),
        pytest.param("type A = int\nB = A | None\nC = 1 + 2\n", ["A", "B"], marks=NEEDS_TYPE_STATEMENT),
    ],
)
@pytest.mark.allow_direct_assert("a pure function's result is compared with the parameter")
def test_alias_names(source: str, names: list[str]) -> None:
    """The module-level aliases of a source, by each form; other bindings are none."""
    assert check_stored_builds.alias_names(source) == names


@pytest.mark.allow_direct_assert("the counts the ratchet prints for a tree are the contract")
def test_ratchet_counts_lines_that_only_fall(tmp_path: Path) -> None:
    """The ratchet counts the bug, legacy and upstream lines per kind; on-purpose lines and a broken table differ."""
    table = tmp_path / "tree" / check_stored_builds.EXEMPTIONS
    table.parent.mkdir(parents=True)
    table.write_text(
        "".join(f'[[exempt]]\nkind = "{kind}"\n\n' for kind in ("bug", "bug", "legacy", "on-purpose", "upstream")),
        encoding="utf-8",
    )
    script = [
        sys.executable,
        str(check_stored_builds.ROOT / "scripts" / "check_ratchets.py"),
        "--count",
        str(table.parents[1]),
    ]
    counts = json.loads(subprocess.run(script, check=True, capture_output=True, text=True).stdout)
    assert counts == {
        f"allowlist:stored-build-exemptions:{kind}": {check_stored_builds.EXEMPTIONS: count}
        for kind, count in (("bug", 2), ("legacy", 1), ("upstream", 1))
    }
    table.write_text("[[exempt]\n", encoding="utf-8")
    counts = json.loads(subprocess.run(script, check=True, capture_output=True, text=True).stdout)
    assert counts == {"allowlist:stored-build-exemptions:unreadable": {check_stored_builds.EXEMPTIONS: 1}}
