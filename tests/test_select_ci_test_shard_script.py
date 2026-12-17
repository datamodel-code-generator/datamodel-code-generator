"""Tests for CI test shard selection."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import select_ci_test_shard
from tests.conftest import assert_output

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "select_ci_test_shard.py"
SHARDED_TESTS = "tests/api_generation/test_client_typing.py"
SELECTIONS = {"all": (), "keyword": ("-k", "pagination or streams")}
DATA = Path(__file__).parent / "data/ci_shards"
PAYLOAD_VALIDATION_FILE = "tests/main/test_payload_validation.py"
SHAPE_FAMILIES_FILE = "tests/main/test_shape_families.py"


def _run_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def test_recipe_discovers_split_nodeids(tmp_path: Path) -> None:
    """Split-file nodeids are generated from source instead of hand-written lists; a case-grouped file is one item."""
    recipe_path = tmp_path / "recipe.json"
    _run_script("--write-recipe", str(recipe_path))

    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    nodeids = {item["nodeid"] for item in recipe["items"]}
    shape_nodeids = {nodeid for nodeid in nodeids if nodeid.startswith(f"{SHAPE_FAMILIES_FILE}::")}

    assert_output(
        json.dumps(
            {
                "split_file_excluded": SHAPE_FAMILIES_FILE not in nodeids,
                "first_function": f"{SHAPE_FAMILIES_FILE}::test_families_enumerate_their_stated_bound" in nodeids,
                "last_function": f"{SHAPE_FAMILIES_FILE}::test_presentation_options_keep_the_verdicts" in nodeids,
                "multiple_functions": len(shape_nodeids) >= 10,
                "case_grouped_file_is_one_item": {
                    nodeid for nodeid in nodeids if nodeid.startswith(PAYLOAD_VALIDATION_FILE)
                }
                == {PAYLOAD_VALIDATION_FILE},
            },
            sort_keys=True,
        )
        + "\n",
    )


def _collect(*args: str) -> list[str]:
    environment = {name: value for name, value in os.environ.items() if name != "PYTEST_ADDOPTS"}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", SHARDED_TESTS, *args],
        cwd=ROOT,
        env={**environment, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    return [line for line in result.stdout.splitlines() if "::" in line]


@pytest.mark.parametrize("name", SELECTIONS)
def test_test_shard_option_partitions_collection(name: str) -> None:
    """The pytest --test-shard shards of one collection select each test once, also after keyword deselection."""
    collected = _collect(*SELECTIONS[name])
    shards = [_collect(*SELECTIONS[name], f"--test-shard={index}/3") for index in range(1, 4)]
    selected = [nodeid for shard in shards for nodeid in shard]
    assert_output(
        json.dumps(
            {
                "complete": sorted(selected) == sorted(collected),
                "disjoint": len(selected) == len(set(selected)),
                "every_shard_selects": all(shards),
            },
            sort_keys=True,
        )
        + "\n"
    )


def test_test_part_option_partitions_one_node() -> None:
    """The pytest --test-part parts of a node id select each of its tests once and keep every test outside it."""
    base = f"{SHARDED_TESTS}::test_client_typing"
    collected = _collect()
    inside = sorted(nodeid for nodeid in collected if nodeid.startswith(f"{base}["))
    outside = sorted(nodeid for nodeid in collected if not nodeid.startswith(f"{base}["))
    parts = [_collect(f"--test-part={base}@{index}/3") for index in range(1, 4)]
    selected = [nodeid for part in parts for nodeid in part if nodeid.startswith(f"{base}[")]
    assert_output(
        json.dumps(
            {
                "complete": sorted(selected) == inside,
                "disjoint": len(selected) == len(set(selected)),
                "every_part_selects": all(set(part) - set(outside) for part in parts),
                "keeps_others": all(sorted(set(part) & set(outside)) == outside for part in parts),
                "similar_names_kept": f"{SHARDED_TESTS}::test_client_typing_adapters" in outside,
            },
            sort_keys=True,
        )
        + "\n",
    )


@pytest.mark.parametrize("shard_total", [2, 3, 18])
def test_recipe_round_trip_selects_disjoint_shards(tmp_path: Path, shard_total: int) -> None:
    """The shards of a generated recipe select every item once, or each ``ITEM@INDEX/TOTAL`` part of it once."""
    recipe_path = tmp_path / "recipe.json"
    _run_script("--write-recipe", str(recipe_path))

    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    expected_nodeids = {item["nodeid"] for item in recipe["items"]}
    parts: dict[str, list[str]] = {}

    for shard_index in range(1, shard_total + 1):
        result = _run_script(str(shard_index), str(shard_total), "--recipe", str(recipe_path))
        for line in result.stdout.splitlines():
            part_line = line if select_ci_test_shard.PART_PATTERN.fullmatch(line) else f"{line}@1/1"
            base, _, part = part_line.rpartition("@")
            parts.setdefault(base, []).append(part)

    assert_output(
        json.dumps(
            {
                "complete": set(parts) == expected_nodeids,
                "disjoint": all(
                    sorted(selected) == sorted(f"{index}/{len(selected)}" for index in range(1, len(selected) + 1))
                    for selected in parts.values()
                ),
            },
            sort_keys=True,
        )
        + "\n",
    )


@pytest.mark.parametrize("heavy", [False, True])
def test_only_an_item_heavier_than_a_shard_share_is_split(heavy: bool) -> None:
    """Items that fill no shard stay whole; an item heavier than a whole share is split into parts."""
    weights = {f"tests/test_{index}.py": 100 for index in range(8)}
    if heavy:
        weights["tests/test_heavy.py"] = 900
    selected = [select_ci_test_shard.select_parted_shard(weights, index, 4) for index in range(1, 5)]
    assert_output(
        json.dumps(
            {
                "parts": [len(part) for part in selected],
                "split": any("@" in line for part in selected for line in part),
            },
            sort_keys=True,
        )
        + "\n"
    )


@pytest.mark.parametrize(
    "case", json.loads((Path(__file__).parent / "data/ci_shards/cases.json").read_text(encoding="utf-8"))
)
def test_recipe_cli_validates_external_cases(case: str, tmp_path: Path) -> None:
    """Validate real recipes through the same entry point as CI."""
    from contextlib import redirect_stdout
    from io import StringIO

    data = json.loads((Path(__file__).parent / "data/ci_shards/cases.json").read_text(encoding="utf-8"))[case]
    recipe = tmp_path / "recipe.json"
    recipe.write_text(json.dumps({"version": data.get("version", 1), "items": data["items"]}), encoding="utf-8")
    output = StringIO()
    with redirect_stdout(output):
        try:
            select_ci_test_shard.main([*data["args"], "--recipe", str(recipe)])
        except SystemExit as error:
            output.write(f"error: {error}\n")
    assert_output(output.getvalue())


@pytest.mark.parametrize("profile", select_ci_test_shard.PROFILES)
def test_discovery_includes_new_files_and_methods(tmp_path: Path, profile: str) -> None:
    """Discover unknown tests and keep deterministic recipes across enumeration order."""
    from contextlib import redirect_stdout
    from io import StringIO

    data = Path(__file__).parent / "data/ci_shards/tree"
    shutil.copytree(data, tmp_path, dirs_exist_ok=True)
    recipe = tmp_path / "recipe.json"
    previous = Path.cwd()
    out = StringIO()
    try:
        os.chdir(tmp_path)
        select_ci_test_shard.main(["--profile", profile, "--write-recipe", str(recipe)])
        with redirect_stdout(out):
            select_ci_test_shard.main(["1", "2", "--profile", profile, "--write-recipe", str(recipe)])
    finally:
        os.chdir(previous)
    items = json.loads(recipe.read_text(encoding="utf-8"))["items"]
    file = tmp_path / "tests/test_new.py"
    file.write_text(file.read_text(encoding="utf-8") + "\n" * 1000, encoding="utf-8")
    try:
        os.chdir(tmp_path)
        select_ci_test_shard.main(["--profile", profile, "--write-recipe", str(recipe)])
    finally:
        os.chdir(previous)
    padded_items = json.loads(recipe.read_text(encoding="utf-8"))["items"]
    reversed_recipe = tmp_path / "reversed.json"
    reversed_recipe.write_text(json.dumps({"version": 1, "items": items[::-1]}), encoding="utf-8")
    reversed_out = StringIO()
    with redirect_stdout(reversed_out):
        select_ci_test_shard.main(["1", "2", "--recipe", str(reversed_recipe)])
    recorded = json.loads(select_ci_test_shard.WEIGHTS_PATH.read_text(encoding="utf-8"))["profiles"][profile]
    recorded_weights = {**recorded["files"], **recorded["nodes"]}

    def is_recorded(nodeid: str) -> bool:
        return any(key == nodeid or key.startswith(f"{nodeid}::") for key in recorded_weights)

    assert_output(
        json.dumps(
            {
                "weight_from": {
                    item["nodeid"]: "recorded" if is_recorded(item["nodeid"]) else "estimated" for item in items
                },
                "positive_weights": all(item["weight"] > 0 for item in items),
                "recorded_weights_used": all(
                    item["weight"] == recorded_weights[item["nodeid"]]
                    for item in items
                    if item["nodeid"] in recorded_weights
                ),
                "source_size_independent": items == padded_items,
                "order_independent": out.getvalue() == reversed_out.getvalue(),
            },
            sort_keys=True,
            indent=2,
        )
        + "\n"
    )


@pytest.mark.parametrize("case", json.loads((DATA / "weights_cases.json").read_text(encoding="utf-8")))
def test_weights_cli_validates_external_cases(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Record JUnit durations into measured weights and reject malformed weight documents."""
    from contextlib import redirect_stdout
    from io import StringIO

    data = json.loads((DATA / "weights_cases.json").read_text(encoding="utf-8"))[case]
    shutil.copytree(DATA / "tree", tmp_path, dirs_exist_ok=True)
    shutil.copytree(DATA / "junit", tmp_path / "junit")
    weights = tmp_path / "weights.json"
    weights.write_text(
        json.dumps(data["weights"])
        if "weights" in data
        else select_ci_test_shard.WEIGHTS_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    output = StringIO()
    with redirect_stdout(output):
        try:
            for args in data["runs"]:
                select_ci_test_shard.main([*args, "--weights", "weights.json"])
        except SystemExit as error:
            output.write(f"error: {error}\n")
    if (profile := data.get("dump")) is not None:
        recorded = json.loads(weights.read_text(encoding="utf-8"))["profiles"][profile]
        output.write(json.dumps(recorded, indent=2, sort_keys=True) + "\n")
    if (recipe := data.get("recipe")) is not None:
        output.write((tmp_path / recipe).read_text(encoding="utf-8"))
    assert_output(output.getvalue())
