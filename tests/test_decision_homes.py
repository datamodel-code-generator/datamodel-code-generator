"""Tests for the decision homes of scripts/decision_homes.py: homes and callers are definitions their rows name.

heki's contracts (`scripts/build_heki_contracts.py`) keep the reads of a row's homes inside its home modules and
callers. The passes a placement row puts its decision after are declared and write a fact the row reads.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, get_args

import pytest
import tomllib

from scripts._decision_home_reads import builder_problems, default_repo, missing
from scripts._package_layers import SOURCE_ROOT, Layer
from scripts.build_architecture_docs import (
    DECISION_BEGIN_MARKER,
    DECISION_END_MARKER,
    PLACEMENT_BEGIN_MARKER,
    PLACEMENT_END_MARKER,
    generate_decision_table,
    generate_placement_table,
)
from scripts.decision_homes import (
    BUILDER_HOMES,
    DECISION_HOMES,
    LAYER,
    MODULE_SCOPE,
    PLACEMENTS,
    BuilderHome,
    Caller,
    DecisionHome,
    Home,
    Mark,
    Placement,
    intersects,
    read_places,
)
from scripts.fact_tables import Fact, RenderFact
from scripts.pass_decls import DECISION_DECLS, PASS_DECLS
from scripts.where import SPAN, Page, Repo

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


pytestmark = pytest.mark.xdist_group("where-repo")
"""`scripts/where.py` parses the package and the scripts once per process (`Repo`)."""
ROOT = Path(__file__).parents[1]
PACKAGE = "datamodel_code_generator"


def _named(home: Home, cell: str) -> bool:
    """Return whether a cell names a home: its file in a code span, and the last part of its name in one."""
    spans = SPAN.findall(cell)
    files = {file for span in spans if (file := span.partition(":")[0]).endswith(".py")}
    words = {word for span in spans for word in re.findall(r"[A-Za-z_]\w*", span)}
    cited = any(home.path == file or home.path.endswith(f"/{file}") for file in files)
    return cited and (not home.name or home.name.rpartition(".")[2] in words)


def _gap(place: Caller) -> str | None:
    """Return what src/ lacks of a place: its layer, its directory, or its module, definition (`missing`) or class.

    A place may name an attribute of a class src/ defines (a field the decision reads); no code runs in it.
    """
    if place.path.startswith(LAYER):
        layer = place.path.removeprefix(LAYER)
        return None if layer in get_args(Layer) else f"{layer} is no layer of scripts/_package_layers.py"
    if place.path.endswith("/"):
        package = (SOURCE_ROOT / place.path / "__init__.py").is_file()
        return None if package else f"src/{PACKAGE}/{place.path} is no package"
    if place.name == MODULE_SCOPE:
        return missing(Home(place.path))
    owner, _, _ = place.name.rpartition(".")
    gap = missing(Home(place.path, place.name))
    return None if gap and owner and missing(Home(place.path, owner)) is None else gap


def _note_paths(note: str) -> list[str]:
    """Return the modules and directories of the package a note names in code spans."""
    return [
        span
        for span in SPAN.findall(note)
        if (path := span.partition(":")[0]) != "__init__.py"
        and not path.startswith("/")
        and path.endswith((".py", "/"))
        and ((SOURCE_ROOT / path).is_file() if path.endswith(".py") else (SOURCE_ROOT / path / "__init__.py").is_file())
    ]


def _problems(records: Iterable[DecisionHome]) -> list[str]:
    """Return what is wrong with records: a home or place src/ lacks, a home its core cell does not name, or no home.

    A note names no module or directory of the package (the listing names the places), and an unrouted place is no
    caller, nor overlaps one (it is neither held by a caller nor holds one).
    """
    problems: list[str] = []
    for record in records:
        key = f"{record.decision[:60]}..."
        if not record.homes:
            problems.append(f"{key}: no home")
        for home in record.homes:
            if (gap := missing(home)) is not None:
                problems.append(f"{key}: {gap}")
            elif not _named(home, record.core):
                problems.append(f"{key}: the core cell does not name {':'.join(filter(None, home))}")
        for place in (*record.callers, *record.unrouted):
            if (gap := _gap(place)) is not None:
                problems.append(f"{key}: {gap}")
            problems.extend(f"{key}: a note names {path}" for path in _note_paths(place.note))
        problems.extend(
            f"{key}: {':'.join(filter(None, place[:2]))} is unrouted and overlaps the caller "
            f"{':'.join(filter(None, caller[:2]))}"
            for place in record.unrouted
            for caller in record.callers
            if intersects(caller, place)
        )
    return problems


def placement_problems(records: Iterable[Placement]) -> list[str]:
    """Return what is wrong with placement records: a pass that is not declared or writes none of the row's facts.

    A pass of ``after`` is a pass or a decision of ``scripts/pass_decls.py`` that writes a fact the row reads, as
    `scripts/check_pass_pipeline.py` asks of an ``After`` edge, and the place cell names it in a code span; a pass the
    place cell names is in ``after``. Every fact is a member of ``Fact`` or ``RenderFact``, and no two records read
    the same.
    """
    declared = {decl.name: decl for decl in (*PASS_DECLS, *DECISION_DECLS.values())}
    problems: list[str] = []
    for record in records:
        key = f"{record.reads[:60]}..."
        spans = SPAN.findall(record.place)
        problems.extend(
            f"{key}: {fact!r} is no member of Fact or RenderFact"
            for fact in record.facts
            if not isinstance(fact, (Fact, RenderFact))
        )
        for name in record.after:
            if (decl := declared.get(name)) is None:
                problems.append(f"{key}: {name} is no pass of scripts/pass_decls.py")
            elif not decl.writes & record.facts:
                problems.append(f"{key}: after {name}, which writes none of its facts")
            if name not in spans:
                problems.append(f"{key}: the place cell does not name {name}")
        problems.extend(
            f"{key}: the place cell names {name}, which after leaves out"
            for name in spans
            if name in declared and name not in record.after
        )
    repeated = [reads for reads, count in Counter(record.reads for record in records).items() if count > 1]
    problems.extend(f"{reads[:60]}...: recorded more than once" for reads in repeated)
    return problems


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_decision_homes_are_defined_in_src() -> None:
    """Every home of a record is a definition of src/ that the record's core cell names."""
    problems = _problems(DECISION_HOMES)

    assert not problems, "\n".join(problems)


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_places_of_an_adapters_cell_are_read_back() -> None:
    """The places a cell lists are the callers and unrouted places of its record, which `where` reads from the page."""
    problems = [
        f"{record.decision[:60]}...: the cell lists {read} for {places}"
        for record in DECISION_HOMES
        if (read := sorted(read_places(record.adapters)))
        != (places := sorted(Caller(place.path, place.name) for place in (*record.callers, *record.unrouted)))
    ]

    assert not problems, "\n".join(problems)


@pytest.mark.allow_direct_assert("a pure rule of two strings, checked as a table")
def test_a_place_holds_the_scopes_below_it() -> None:
    """A def holds its scopes within, a module its defs, a directory its modules and a layer the modules it holds."""
    assert [
        Caller("types.py", "DataType").holds("types.py", "DataType.type_hint"),
        Caller("types.py", "DataType").holds("types.py", "Other"),
        Caller("types.py").holds("types.py", "anything"),
        Caller("types.py").holds("model/base.py"),
        Caller("parser/").holds("parser/_passes/modules.py"),
        Caller("parser/").holds("types.py"),
        Caller(f"{LAYER}parser-passes").holds("parser/_passes/modules.py"),
        Caller(f"{LAYER}parser-passes").holds("parser/jsonschema.py"),
    ] == [True, False, True, False, True, False, True, False]


@pytest.mark.allow_direct_assert("a pure rule of two places, checked as a table")
def test_places_intersect_in_either_direction() -> None:
    """A def, class, module, directory or layer shares a scope with what holds it or lies within it, not a sibling."""
    assert [
        intersects(Caller("types.py", "DataType.a"), Caller("types.py", "DataType")),
        intersects(Caller("types.py", "DataType"), Caller("types.py", "DataType.a")),
        intersects(Caller("types.py", "DataType.a"), Caller("types.py", "DataType.b")),
        intersects(Caller("types.py"), Caller("types.py", MODULE_SCOPE)),
        intersects(Caller("types.py", MODULE_SCOPE), Caller("types.py", "DataType")),
        intersects(Caller("parser/"), Caller("parser/avro.py", "AvroParser")),
        intersects(Caller("parser/avro.py", "AvroParser"), Caller("parser/")),
        intersects(Caller(f"{LAYER}parser-passes"), Caller("parser/")),
        intersects(Caller(f"{LAYER}parser-passes"), Caller("model/")),
        intersects(Caller(f"{LAYER}parser-passes"), Caller("parser/avro.py")),
    ] == [True, True, False, True, False, True, True, True, False, False]


def _held_reports(records: Iterable[DecisionHome], entries: Iterable[Mapping[str, object]]) -> list[str]:
    """Return the reported reads of a row's homes that a module, directory or layer among its callers holds.

    Such a caller would let heki drop a read the baseline records as debt: a row names the def that reads its home
    instead, or leaves the read reported.
    """
    reads = [
        (str(entry["target"]), str(entry["path"]).removeprefix(f"src/{PACKAGE}/"), str(entry["qualname"]))
        for entry in entries
        if entry.get("rule_code") == "MUT204"
    ]
    problems: list[str] = []
    for record in records:
        targets = {_dotted(home) for home in record.homes}
        problems.extend(
            f"{record.decision[:60]}...: {place.path} holds the reported read {path}:{qualname} of {target}"
            for place in record.callers
            if not place.name
            for target, path, qualname in reads
            if target in targets and place.holds(path, qualname)
        )
    return problems


def _dotted(home: Home) -> str:
    """Return the dotted path of a home's definition, as heki names its target."""
    parts = home.path.removesuffix(".py").split("/")
    return ".".join([PACKAGE, *parts[: -1 if parts[-1] == "__init__" else None], home.name])


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_whole_callers_hold_no_reported_read() -> None:
    """No module, directory or layer that a row names as a caller holds a read of its homes the baseline records."""
    baseline = tomllib.loads((ROOT / "scripts" / "heki_baseline.toml").read_text(encoding="utf-8"))
    problems = _held_reports(DECISION_HOMES, baseline["entries"])

    assert not problems, "\n".join(problems)


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_decisions_are_recorded_once() -> None:
    """No two records hold the same decision."""
    repeated = [decision for decision, count in Counter(r.decision for r in DECISION_HOMES).items() if count > 1]

    assert not repeated, "\n".join(repeated)


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_the_page_table_is_written_from_the_records() -> None:
    """The decision table of docs/architecture.md is the table the records write, row for row."""
    docs = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    written = f"{DECISION_BEGIN_MARKER}{generate_decision_table()}{DECISION_END_MARKER}"

    assert written in docs, "docs/architecture.md: run python scripts/build_architecture_docs.py"


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_placements_name_declared_passes_that_write_their_facts() -> None:
    """Every pass a placement row puts its decision after is declared, named by its place and writes a fact it reads."""
    problems = placement_problems(PLACEMENTS)

    assert not problems, "\n".join(problems)


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_the_placement_table_is_written_from_the_records() -> None:
    """The placement table of docs/architecture.md is the table the records write, row for row."""
    docs = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    written = f"{PLACEMENT_BEGIN_MARKER}{generate_placement_table()}{PLACEMENT_END_MARKER}"

    assert written in docs, "docs/architecture.md: run python scripts/build_architecture_docs.py"


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_builder_homes_are_stated_and_defined() -> None:
    """Every builder record's passage is on the page and names its builder; src/ defines what it names."""
    page = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    problems = builder_problems(default_repo(), BUILDER_HOMES, page)

    assert not problems, "\n".join(problems)


SEEDED = (
    DecisionHome(
        "seeded: homes src/ lacks",
        homes=(
            Home("types.py", "no_such_decision"),
            Home("no_such_module.py", "decide"),
            Home("types.py", "DataType.no_such_member"),
            Home("parser/_intersection.py", "json_values_equal"),
        ),
        core="`types.py`: `no_such_decision`, `DataType.no_such_member`; `no_such_module.py:decide`; "
        "`parser/_intersection.py:json_values_equal`",
        callers=(Caller("types.py", "no_such_site"), Caller("no_such_dir/"), Caller(f"{LAYER}no-such-layer")),
    ),
    DecisionHome(
        "seeded: a home the core cell does not name",
        homes=(Home("types.py", "DataType.admits_none"), Home("_json_schema.py")),
        core="`types.py:DataType`",
        callers=(Caller("types.py", "DataType.admits_none"),),
    ),
    DecisionHome(
        "seeded: a note that names a module",
        homes=(Home("types.py", "DataType"),),
        core="`types.py:DataType`",
        callers=(Caller("parser/avro.py", note="it reads `NULL_SCHEMA`, as `_json_schema.py` does"),),
    ),
    DecisionHome(
        "seeded: an unrouted place a caller holds",
        homes=(Home("types.py", "DataType"),),
        core="`types.py:DataType`",
        callers=(Caller("parser/"), Caller("types.py", "DataType")),
        unrouted=(Caller("parser/avro.py"), Caller("types.py", "DataType")),
    ),
    DecisionHome(
        "seeded: an unrouted place that holds a caller",
        homes=(Home("types.py", "DataType"),),
        core="`types.py:DataType`",
        callers=(
            Caller("types.py", "DataType.admits_none"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._get_ref_raw_schema"),
            Caller(f"{LAYER}parser-passes"),
            Caller("__main__.py", "_print_json_schema"),
        ),
        unrouted=(
            Caller("types.py", "DataType"),
            Caller("parser/jsonschema.py", "JsonSchemaParser._parse_file"),
            Caller("parser/_passes/"),
            Caller("__main__.py", MODULE_SCOPE),
            Caller("parser/avro.py"),
        ),
    ),
    DecisionHome("seeded: no home", homes=(), core="", callers=()),
)
"""Records whose homes or places src/ does not define, that their cells do not name, or whose places overlap."""


@pytest.mark.allow_direct_assert("the problems of seeded records are the check's verdict, not a stored output")
def test_decision_home_check_fails_on_seeded_records() -> None:
    """A missing home or place, an import, an unnamed home, a module a note names, an unrouted caller are problems."""
    assert _problems(SEEDED) == [
        "seeded: homes src/ lacks...: types.py defines no no_such_decision",
        f"seeded: homes src/ lacks...: src/{PACKAGE}/no_such_module.py does not exist",
        "seeded: homes src/ lacks...: types.py defines no DataType.no_such_member",
        "seeded: homes src/ lacks...: parser/_intersection.py defines no json_values_equal",
        "seeded: homes src/ lacks...: types.py defines no no_such_site",
        f"seeded: homes src/ lacks...: src/{PACKAGE}/no_such_dir/ is no package",
        "seeded: homes src/ lacks...: no-such-layer is no layer of scripts/_package_layers.py",
        "seeded: a home the core cell does not name...: the core cell does not name types.py:DataType.admits_none",
        "seeded: a home the core cell does not name...: the core cell does not name _json_schema.py",
        "seeded: a note that names a module...: a note names _json_schema.py",
        "seeded: an unrouted place a caller holds...: parser/avro.py is unrouted and overlaps the caller parser/",
        (
            "seeded: an unrouted place a caller holds...: types.py:DataType is unrouted and overlaps the caller "
            "types.py:DataType"
        ),
        (
            "seeded: an unrouted place that holds a caller...: types.py:DataType is unrouted and overlaps the caller "
            "types.py:DataType.admits_none"
        ),
        (
            "seeded: an unrouted place that holds a caller...: parser/_passes/ is unrouted and overlaps the caller "
            "layer:parser-passes"
        ),
        "seeded: no home...: no home",
    ]


@pytest.mark.allow_direct_assert("the problems of seeded records are the check's verdict, not a stored output")
def test_whole_caller_check_fails_on_a_seeded_reported_read() -> None:
    """A directory caller holding a recorded read of the row's home is a problem; a def caller and another home not."""
    record = SEEDED[3]._replace(unrouted=())
    entries = [
        {"rule_code": "MUT204", "target": f"{PACKAGE}.types.DataType", "path": f"src/{PACKAGE}/parser/avro.py"}
        | {"qualname": qualname}
        for qualname in ("<module>", "AvroParser.parse")
    ] + [
        {"rule_code": "MUT204", "target": f"{PACKAGE}.types.DataTypeManager", "path": f"src/{PACKAGE}/parser/x.py"}
        | {"qualname": "f"},
        {"rule_code": "MUT204", "target": f"{PACKAGE}.types.DataType", "path": f"src/{PACKAGE}/types.py"}
        | {"qualname": "DataType.copy"},
    ]

    assert _held_reports([record], entries) == [
        f"seeded: an unrouted place a caller holds...: parser/ holds the reported read parser/avro.py:{qualname} of "
        f"{PACKAGE}.types.DataType"
        for qualname in ("<module>", "AvroParser.parse")
    ]


SEEDED_BUILDER_PACKAGE = {
    "parser/__init__.py": "",
    "parser/_schema_dispatch.py": (
        "class Row:\n    pass\n\n\nclass Default:\n    pass\n\n\nclass DispatchTable:\n    pass\n"
    ),
    "parser/kinds.py": (
        "from datamodel_code_generator.parser._schema_dispatch import Default, DispatchTable, Row\n\n\n"
        "class Parser:\n"
        "    def _build_enum(self, site):\n        return site\n\n"
        "    _ROWS = (Row('enum', None, _build_enum),)\n"
        "    _TABLE = DispatchTable(_ROWS, Default('default', None))\n"
        "    _OTHER = DispatchTable((), Default('other', None))\n\n"
        "    def parse_site(self, site):\n        return self._TABLE.choose(self, site)\n"
    ),
    "parser/maps.py": (
        "def build_map(parser):\n    return part(parser)\n\n\n"
        "def part(parser):\n    return parser.data_type(is_dict=True)\n\n\n"
        "def unreached(parser):\n    return parser\n"
    ),
    "model.py": "class Ref:\n    pass\n\n\ndef name_model():\n    return Ref()\n",
}
"""A package with a dispatch table in ``parser/kinds.py`` and an object-map builder in ``parser/maps.py``.

``_OTHER`` is a table no record holds, ``_ROWS`` holds rows but is no table, and ``build_map`` does not reach
``unreached``.
"""

SEEDED_BUILDERS = (
    BuilderHome(
        output="seeded: a parse of the table",
        prose="the table that `parse_site` chooses from",
        builder=Home("parser/kinds.py", "Parser.parse_site"),
        table=Home("parser/kinds.py", "Parser._TABLE"),
    ),
    BuilderHome(
        output="seeded: a map",
        prose="one builder (`build_map`)",
        builder=Home("parser/maps.py", "build_map"),
        marks=(Mark(f"{PACKAGE}.types.DataType", "is_dict", value=True),),
        parts=(Home("parser/maps.py", "part"),),
        within="parser/",
    ),
    BuilderHome(
        output="seeded: a named model",
        prose="Names come from `name_model`.",
        builder=Home("model.py", "name_model"),
        marks=(Mark(f"{PACKAGE}.model.Ref"),),
    ),
)
"""Records of the seeded package that its page states."""

SEEDED_BUILDER_PAGE = (
    "Each site takes the table that\n`parse_site` chooses from. A map has one builder (`build_map`). Names come from "
    "`name_model`."
)


def _seeded_builder_repo(root: Path) -> Repo:
    """Write the seeded builder package under a root and return the repository read there."""
    package = root / "src" / PACKAGE
    (root / "scripts").mkdir()
    for name, text in SEEDED_BUILDER_PACKAGE.items():
        (package / name).parent.mkdir(parents=True, exist_ok=True)
        (package / name).write_text(text, encoding="utf-8")
    return Repo(root, Page([], [], [], []))


@pytest.mark.allow_direct_assert("the problems of seeded records are the check's verdict, not a stored output")
def test_builder_problems_on_seeded_records(tmp_path: Path) -> None:
    """A passage the page lacks or that names another builder, a missing def, no table, no reach are problems."""
    records = (
        *SEEDED_BUILDERS,
        BuilderHome(
            output="seeded: a passage the page lacks",
            prose="the builder (`build_map`) of nothing",
            builder=Home("parser/maps.py", "build_map"),
            marks=(Mark("build"),),
        ),
        BuilderHome(
            output="seeded: a passage that names another builder",
            prose="one builder (`build_map`)",
            builder=Home("parser/maps.py", "part"),
            table=Home("parser/kinds.py", "Parser._ROWS"),
            marks=(Mark("build"),),
            parts=(Home("parser/maps.py", "unreached"), Home("parser/maps.py", "no_such_part")),
        ),
        BuilderHome(
            output="seeded: tables src/ lacks",
            prose="one builder (`build_map`)",
            builder=Home("parser/maps.py", "build_map"),
            table=Home("parser/no_such_module.py", "Parser._TABLE"),
        ),
        BuilderHome(
            output="seeded: a table of a class src/ lacks",
            prose="one builder (`build_map`)",
            builder=Home("parser/maps.py", "build_map"),
            table=Home("parser/kinds.py", "NoSuchParser._TABLE"),
        ),
        BuilderHome(
            output="seeded: neither a table nor a mark",
            prose="one builder (`build_map`)",
            builder=Home("parser/maps.py", "build_map"),
        ),
    )

    assert builder_problems(_seeded_builder_repo(tmp_path), records, SEEDED_BUILDER_PAGE) == [
        "seeded: a passage the page lacks...: the page has no passage 'the builder (`build_map`) of nothing'",
        "seeded: a passage that names another builder...: the passage does not name part",
        "seeded: a passage that names another builder...: a record states either a table or a mark",
        "seeded: a passage that names another builder...: parser/maps.py defines no no_such_part",
        ("seeded: a passage that names another builder...: parser/kinds.py assigns no dispatch table to Parser._ROWS"),
        "seeded: a passage that names another builder...: the builder does not reach parser/maps.py:unreached",
        "seeded: a passage that names another builder...: the builder does not reach parser/maps.py:no_such_part",
        "seeded: tables src/ lacks...: parser/no_such_module.py assigns no dispatch table to Parser._TABLE",
        "seeded: a table of a class src/ lacks...: parser/kinds.py assigns no dispatch table to NoSuchParser._TABLE",
        "seeded: neither a table nor a mark...: a record states either a table or a mark",
        "parser/kinds.py:Parser._OTHER is a dispatch table no record holds",
    ]


SEEDED_PLACEMENTS = (
    Placement("seeded: a pass pass_decls.py lacks", frozenset({Fact.BASES}), "after `no_such_pass`", ("no_such_pass",)),
    Placement(
        "seeded: a pass that writes none of its facts",
        frozenset({Fact.METADATA}),
        "after L2 `name_models`",
        ("name_models",),
    ),
    Placement(
        "seeded: a pass the place cell does not name",
        frozenset({RenderFact.CLASS_NAMES}),
        "after L2",
        ("name_models",),
    ),
    Placement("seeded: a pass the record leaves out", frozenset({Fact.BASES}), "L6, after `apply_generic_base_class`"),
    Placement("seeded: a fact of no fact table", frozenset({"field_set"}), "L1 at that object"),
    Placement("seeded: a fact of no fact table", frozenset(), "any pass"),
)
"""Placement records whose passes are not declared, write none of their facts or differ from their place cell."""


@pytest.mark.allow_direct_assert("the problems of seeded records are the check's verdict, not a stored output")
def test_placement_check_fails_on_seeded_records() -> None:
    """A pass undeclared, writing none of the facts, unnamed or left out, a fact of no table, a repeat: problems."""
    assert placement_problems(SEEDED_PLACEMENTS) == [
        "seeded: a pass pass_decls.py lacks...: no_such_pass is no pass of scripts/pass_decls.py",
        "seeded: a pass that writes none of its facts...: after name_models, which writes none of its facts",
        "seeded: a pass the place cell does not name...: the place cell does not name name_models",
        (
            "seeded: a pass the record leaves out...: "
            "the place cell names apply_generic_base_class, which after leaves out"
        ),
        "seeded: a fact of no fact table...: 'field_set' is no member of Fact or RenderFact",
        "seeded: a fact of no fact table...: recorded more than once",
    ]
