"""Select deterministic pytest shards for CI."""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
from collections import Counter
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

EXCLUDED_PARTS = frozenset({"__pycache__", "cli_doc", "data"})
PAYLOAD_VALIDATION_FILE = "tests/main/test_payload_validation.py"
SPLIT_NODE_FILES = frozenset({
    PAYLOAD_VALIDATION_FILE,
    "tests/api_generation/test_client_bindings.py",
    "tests/main/test_decision_tables.py",
    "tests/main/test_schema_intersection_shapes.py",
    "tests/main/test_shape_families.py",
    "tests/main/test_shape_family_invariants.py",
})
CASE_GROUPED_FILES = frozenset({PAYLOAD_VALIDATION_FILE})
"""Split files whose test functions share what one process builds for each case, an ``xdist_group`` per case.

They are measured per function like the other split files, but a recipe lists each as one item, whose ``--test-part``
parts keep the tests of a case together; ``--exclude`` takes such a file whole, not one of its test functions.
"""
PART_PATTERN = re.compile(r"(?P<base>.+)@[1-9][0-9]*/[1-9][0-9]*")
RECIPE_VERSION = 1
WEIGHTS_VERSION = 4
SLOW_TEST_MS = 1000
PART_DIVISORS = (1, 2, 3, 4, 6, 8)
SPLIT_TOLERANCE = 1.01
PROFILES = ("3.10", "3.11", "3.12", "3.13", "3.14", "3.15", "windows", "macos", "e2e")
TESTS_ROOT = Path("tests")
WEIGHTS_PATH = Path(__file__).with_name("ci_shard_weights.json")

Weights = dict[str, int]
Profile = tuple[Weights, Weights]


def _as_posix(path: Path) -> str:
    return path.as_posix()


def _collect_split_nodeids(path: Path) -> list[str]:
    module = ast.parse(path.read_text(encoding="utf-8"), filename=_as_posix(path))
    nodeids: list[str] = []

    for node in module.body:
        match node:
            case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) if name.startswith("test_"):
                nodeids.append(f"{_as_posix(path)}::{name}")
            case ast.ClassDef(name=class_name) if class_name.startswith("Test"):
                for child in node.body:
                    match child:
                        case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name) if name.startswith("test_"):
                            nodeids.append(f"{_as_posix(path)}::{class_name}::{name}")

    return sorted(nodeids)


def _collect_test_files(root: Path = TESTS_ROOT) -> list[str]:
    """Return every sharded test module below ``root`` in sorted order."""
    files: list[str] = []
    for directory, subdirectories, filenames in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if name not in EXCLUDED_PARTS]
        files.extend(
            (Path(directory) / name).as_posix()
            for name in filenames
            if name.startswith("test_") and name.endswith(".py")
        )
    files.sort()
    return files


def _collect_test_items(root: Path = TESTS_ROOT) -> list[str]:
    files = _collect_test_files(root)
    function_item_files = SPLIT_NODE_FILES - CASE_GROUPED_FILES
    file_items = [file for file in files if file not in function_item_files]
    split_node_items = (
        nodeid
        for split_file in files
        if split_file in function_item_files
        for nodeid in _collect_split_nodeids(Path(split_file))
    )
    file_items.extend(split_node_items)
    file_items.sort()
    return file_items


def median_weight(weights: Mapping[str, int]) -> int:
    if not (ordered := sorted(weights.values())):
        return 1
    middle = len(ordered) // 2
    return (ordered[middle] + ordered[~middle]) // 2


def _is_profile(profile: object) -> bool:
    match profile:
        case {"fast": dict(), "files": dict(files), "nodes": dict(), "slow": dict()} if files:
            return True
    return False


def _read_weights(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    match document:
        case {"version": int(version), "profiles": dict(profiles)} if version == WEIGHTS_VERSION and all(
            _is_profile(profiles.get(name)) for name in PROFILES
        ):
            return document
    msg = f"unsupported shard weights: {path}"
    raise SystemExit(msg)


def _profile_weights(document: dict[str, Any], profile: str) -> Profile:
    measured = document["profiles"][profile]
    return measured["files"], measured["nodes"]


def _item_test_counts(measured: Mapping[str, Weights]) -> Weights:
    slow: dict[str, list[int]] = {}
    for test, weight in measured["slow"].items():
        slow.setdefault(test_item(test), []).append(weight)
    counts: Weights = {}
    for item, weight in (*measured["files"].items(), *measured["nodes"].items()):
        slow_weights = slow.get(item, [])
        fast = max(1, round((weight - sum(slow_weights)) / mean)) if (mean := measured["fast"].get(item)) else 0
        if tests := len(slow_weights) + fast:
            counts[item] = tests
    return counts


def _file_node_means(nodes: Mapping[str, int]) -> Weights:
    totals: dict[str, list[int]] = {}
    for nodeid, weight in nodes.items():
        total = totals.setdefault(nodeid.partition("::")[0], [0, 0])
        total[0] += weight
        total[1] += 1
    return {file: max(1, round(weight / count)) for file, (weight, count) in totals.items()}


def _item_weight(item: str, weights: Profile, fallback: tuple[int, int], node_means: Mapping[str, int]) -> int:
    if "::" not in item:
        return weights[0].get(item, fallback[0])
    return weights[1].get(item) or node_means.get(item.partition("::")[0], fallback[1])


def _is_excluded(item: str, excluded: tuple[str, ...]) -> bool:
    return any(item == path or item.startswith((f"{path}::", f"{path}/")) for path in excluded)


def _excluded_paths(given: Iterable[str]) -> tuple[str, ...]:
    """Split each ``--exclude`` value on whitespace, line endings of either kind included.

    ``!tests/x.py::test_y`` keeps a test of a module the other paths leave out. A value without a path, a path that
    leaves out no test or an unknown test to keep fails: the caller's list was lost or misread.
    """
    values = [value.split() for value in given]
    paths = tuple(dict.fromkeys(path for value in values for path in value))
    items = _collect_test_items()
    kept = {f"!{test}" for path in paths if path[0] == "!" for test in _kept_module_tests(path, paths)}
    if unknown := [
        path for path in paths if path not in kept and not any(_is_excluded(item, (path,)) for item in items)
    ]:
        msg = f"--exclude names no collected test: {', '.join(map(repr, unknown))}"
        raise SystemExit(msg)
    if not all(values):
        msg = "--exclude holds no path"
        raise SystemExit(msg)
    return paths


def _kept_module_tests(kept: str, paths: tuple[str, ...]) -> list[str]:
    """Return the tests of the module that holds a test to keep, none where ``paths`` do not leave the module out."""
    module = kept[1:].partition("::")[0]
    return _collect_split_nodeids(Path(module)) if module in paths else []


def _measured_items(item: str) -> list[str]:
    return _collect_split_nodeids(Path(item)) if item in CASE_GROUPED_FILES else [item]


def _build_recipe_items(
    weights: Profile, excluded: tuple[str, ...] = (), tests: Mapping[str, int] | None = None
) -> list[dict[str, int | str]]:
    """Return each collected item with its weight and, when measured, its number of tests.

    A case-grouped file weighs, and counts, what its test functions would as items of their own.
    """
    fallback = (median_weight(weights[0]), median_weight(weights[1]))
    node_means = _file_node_means(weights[1])
    counts = tests or {}

    def recipe_item(item: str) -> dict[str, int | str]:
        measured = _measured_items(item)
        weight = sum(_item_weight(part, weights, fallback, node_means) for part in measured)
        return {"nodeid": item, "weight": weight} | (
            {"tests": count} if (count := sum(counts.get(part, 0) for part in measured)) else {}
        )

    items = [item for item in _collect_test_items() if not _is_excluded(item, excluded)]
    return [recipe_item(item) for item in (*items, *(path[1:] for path in excluded if path[0] == "!"))]


def test_item(nodeid: str) -> str:
    file = nodeid.partition("::")[0]
    return nodeid.partition("[")[0] if file in SPLIT_NODE_FILES else file


def estimate_test_durations(nodeids: Iterable[str], slow: Mapping[str, int], fast: Mapping[str, int]) -> Weights:
    """Estimate each test's duration from its measured slow time, else the mean of its item's fast tests.

    Tests of items that have neither weigh the median of the measured ones, or 1 when nothing is measured.
    """
    estimates = {nodeid: slow.get(nodeid) or fast.get(test_item(nodeid)) for nodeid in nodeids}
    fallback = median_weight({nodeid: weight for nodeid, weight in estimates.items() if weight})
    return {nodeid: weight or fallback for nodeid, weight in estimates.items()}


def _is_positive(value: object) -> bool:
    return type(value) is int and value > 0


def _validate_recipe_items(items: object) -> list[dict[str, int | str]]:
    if not isinstance(items, list) or not items:
        msg = "recipe items must be a nonempty list"
        raise SystemExit(msg)

    validated: list[dict[str, int | str]] = []
    seen: set[str] = set()
    for item in items:
        match item:
            case {"nodeid": str(nodeid), "weight": weight} if (
                _is_positive(weight)
                and _is_positive(item.get("tests", 1))
                and nodeid.strip()
                and "\n" not in nodeid
                and "\r" not in nodeid
                and nodeid not in seen
            ):
                seen.add(nodeid)
                validated.append(
                    {"nodeid": nodeid, "weight": weight} | ({"tests": item["tests"]} if "tests" in item else {})
                )
            case _:
                msg = f"invalid recipe item: {item!r}"
                raise SystemExit(msg)
    return validated


def _load_recipe_items(path: Path) -> list[dict[str, int | str]]:
    recipe = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(recipe, dict) or recipe.get("version") != RECIPE_VERSION or "items" not in recipe:
        msg = f"unsupported shard recipe: {recipe!r}"
        raise SystemExit(msg)
    return _validate_recipe_items(recipe["items"])


def _write_json(path: Path, document: object, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        json.dumps(document, separators=(",", ":"), sort_keys=True)
        if compact
        else json.dumps(document, indent=2, sort_keys=True)
    )
    path.write_text(text + "\n", encoding="utf-8")


def _module_file(classname: str, modules: dict[str, str]) -> tuple[str, str] | None:
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        if (file := modules.get(".".join(parts[:end]))) is not None:
            return file, "::".join(parts[end:])
    return None


def _milliseconds(totals: dict[str, float]) -> Weights:
    return {key: max(1, round(seconds * 1000)) for key, seconds in sorted(totals.items())}


def _report_durations(path: Path, modules: dict[str, str]) -> dict[str, float]:
    from xml.etree.ElementTree import iterparse  # noqa: PLC0415

    durations: dict[str, float] = {}
    with path.open("rb") as source:
        for _, element in iterparse(source):
            if element.tag != "testcase":
                continue
            located = _module_file(element.get("classname", ""), modules)
            seconds = float(element.get("time", "0"))
            name = element.get("name", "")
            element.clear()
            if located is not None:
                test = "::".join(part for part in (located[0], located[1], name) if part)
                durations[test] = durations.get(test, 0.0) + seconds
    return durations


def _test_medians(runs: list[list[dict[str, float]]]) -> dict[str, float]:
    durations: dict[str, list[float]] = {}
    for reports in runs:
        totals: dict[str, float] = {}
        for report in reports:
            for test, seconds in report.items():
                totals[test] = totals.get(test, 0.0) + seconds
        for test, seconds in totals.items():
            durations.setdefault(test, []).append(seconds)
    return {test: median(seconds) for test, seconds in durations.items()}


def _at_median_speed(report: dict[str, float], medians: dict[str, float]) -> dict[str, float]:
    actual = sum(report.values())
    expected = sum(medians[test] for test in report)
    speed = actual / expected if actual and expected else 1.0
    return {test: seconds / speed for test, seconds in report.items()}


def _junit_weights(runs: list[list[Path]], files: Iterable[str]) -> tuple[Weights, Weights, Weights, Weights]:
    """Measure the sharded modules, split-file test functions, slow tests and fast-test means of CI runs.

    Each run lists the reports of the shards of one group, such as one Python version on one OS, so it runs each test
    once. Each report comes from one job, whose runner may be up to twice as fast as another's: its durations are
    divided by how much longer its tests ran than their medians over the runs, and each test weighs its median of those.
    A test under ``SLOW_TEST_MS`` adds to the mean of its item's fast tests, the estimate of a test with no measured
    slow time when ``--test-part`` or ``--test-shard`` splits an item's tests.
    """
    modules = {file[:-3].replace("/", "."): file for file in files}
    reports = [[_report_durations(path, modules) for path in paths] for paths in runs]
    medians = _test_medians(reports)
    tests = _test_medians([[_at_median_speed(report, medians) for report in run_reports] for run_reports in reports])
    file_totals: dict[str, float] = {}
    node_totals: dict[str, float] = {}
    slow_tests: dict[str, float] = {}
    fast_tests: dict[str, list[float]] = {}
    for test, seconds in tests.items():
        item = test_item(test)
        if seconds * 1000 >= SLOW_TEST_MS:
            slow_tests[test] = seconds
        else:
            fast_tests.setdefault(item, []).append(seconds)
        totals = node_totals if item.partition("::")[0] in SPLIT_NODE_FILES else file_totals
        totals[item] = totals.get(item, 0.0) + seconds
    if not file_totals:
        msg = "no sharded module durations found in JUnit reports"
        raise SystemExit(msg)
    fast_means = {item: sum(seconds) / len(seconds) for item, seconds in fast_tests.items()}
    return _milliseconds(file_totals), _milliseconds(node_totals), _milliseconds(slow_tests), _milliseconds(fast_means)


def _record_weights(path: Path, profile: str, runs: list[list[Path]], *, run_id: str, sha: str) -> None:
    document = _read_weights(path)
    files, nodes, slow, fast = _junit_weights(runs, _collect_test_files())
    document["profiles"][profile] = {
        "fast": fast,
        "files": files,
        "nodes": nodes,
        "provenance": {"run_id": run_id, "sha": sha},
        "slow": slow,
    }
    _write_json(path, document, compact=True)


def _check_shard(shard_index: int, shard_total: int) -> None:
    if not 1 <= shard_index <= shard_total:
        msg = "shard_index must be between 1 and shard_total"
        raise SystemExit(msg)


def _part_base(item: str) -> str:
    return match["base"] if (match := PART_PATTERN.fullmatch(item)) else item


def _assign_shards(weights: Mapping[str, int], shard_total: int) -> tuple[list[list[str]], list[int]]:
    shards: list[list[str]] = [[] for _ in range(shard_total)]
    shard_weights = [0] * shard_total
    holders: dict[str, set[int]] = {}

    if crowded := sorted(base for base, count in Counter(map(_part_base, weights)).items() if count > shard_total):
        msg = f"more parts than {shard_total} shards: {', '.join(crowded)}"
        raise SystemExit(msg)

    for item, weight in sorted(weights.items(), key=lambda item: (-item[1], item[0])):
        held = holders.setdefault(_part_base(item), set())
        target = min(
            (index for index in range(shard_total) if index not in held),
            key=lambda index: (shard_weights[index], len(shards[index]), index),
        )
        held.add(target)
        shards[target].append(item)
        shard_weights[target] += weight

    return shards, shard_weights


def select_shard(weights: Mapping[str, int], shard_index: int, shard_total: int) -> list[str]:
    """Assign node ids to shards heaviest-first and keep that order so xdist starts long tests early.

    Every node id lands in exactly one shard, so the shards of one collection never drop or repeat a test.
    """
    _check_shard(shard_index, shard_total)
    return _assign_shards(weights, shard_total)[0][shard_index - 1]


def _part_items(weights: Mapping[str, int], shard_total: int, divisor: int, tests: Mapping[str, int]) -> dict[str, int]:
    """Divide each item heavier than ``1/divisor`` of a shard's share into ``ITEM@INDEX/TOTAL`` parts.

    Each item gets at most one part per shard and per test it holds, so no part is empty.
    """
    limit = sum(weights.values()) / (divisor * shard_total)
    parted: dict[str, int] = {}
    for item, weight in weights.items():
        if (parts := min(shard_total, tests.get(item, shard_total), math.ceil(weight / limit))) > 1:
            parted.update({f"{item}@{index}/{parts}": math.ceil(weight / parts) for index in range(1, parts + 1)})
        else:
            parted[item] = weight
    return parted


def select_parted_shard(
    weights: Mapping[str, int], shard_index: int, shard_total: int, tests: Mapping[str, int] | None = None
) -> list[str]:
    """Select a shard like ``select_shard``, after splitting heavy items into the parts that shorten the slowest most.

    Items heavier than a shard's share divided by each of ``PART_DIVISORS`` are split, and the split whose slowest
    shard is lightest wins (the finer of equals). Divisor 1 splits only an item heavier than a whole shard's share;
    it wins whenever its slowest shard is within ``SPLIT_TOLERANCE`` of the best, because a weight is only a
    measurement: an item that fills a shard by its weight and runs twice as long by the clock makes that shard the
    slowest of its run, and its parts spread the error over the shards. Every extra part collects its module again,
    so items that fill no shard stay whole unless splitting them is measurably faster.
    pytest runs a part ``ITEM@INDEX/TOTAL`` through ``--test-part``, which splits the item's tests like
    ``--test-shard``, so an item is never split into more parts than ``tests`` counts tests in it.
    """
    _check_shard(shard_index, shard_total)
    counts = tests or {}
    candidates = [weights, *(_part_items(weights, shard_total, divisor, counts) for divisor in PART_DIVISORS)]
    slowest = [(max(_assign_shards(candidate, shard_total)[1]), candidate) for candidate in candidates]
    best = min(weight for weight, _ in slowest)
    share = slowest[1]
    chosen = (
        share[1] if share[0] <= best * SPLIT_TOLERANCE else min(slowest, key=lambda pair: (pair[0], len(pair[1])))[1]
    )
    return select_shard(chosen, shard_index, shard_total)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("shard_index", type=int, nargs="?")
    parser.add_argument("shard_total", type=int, nargs="?")
    parser.add_argument("--profile", choices=PROFILES, default="3.14")
    parser.add_argument("--weights", type=Path, default=WEIGHTS_PATH)
    parser.add_argument("--recipe", type=Path)
    parser.add_argument("--write-recipe", type=Path)
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATHS",
        help="test paths to leave out and !tests of them to keep, split on whitespace",
    )
    parser.add_argument(
        "--junit",
        type=Path,
        nargs="+",
        action="append",
        help="JUnit reports of one CI run of one shard group; repeatable",
    )
    parser.add_argument("--run-id")
    parser.add_argument("--sha")
    args = parser.parse_args(argv)

    if args.junit:
        if args.run_id is None or args.sha is None:
            parser.error("--run-id and --sha are required with --junit")
        _record_weights(args.weights, args.profile, args.junit, run_id=args.run_id, sha=args.sha)
        return

    if args.recipe:
        items = _load_recipe_items(args.recipe)
    else:
        document = _read_weights(args.weights)
        items = _build_recipe_items(
            _profile_weights(document, args.profile),
            _excluded_paths(args.exclude),
            _item_test_counts(document["profiles"][args.profile]),
        )
    if args.write_recipe:
        _write_json(args.write_recipe, {"version": RECIPE_VERSION, "items": items})
        if args.shard_index is None and args.shard_total is None:
            return

    if args.shard_index is None or args.shard_total is None:
        parser.error("shard_index and shard_total are required unless only --write-recipe is used")

    weights = {str(item["nodeid"]): int(item["weight"]) for item in items}
    tests = {str(item["nodeid"]): int(item["tests"]) for item in items if "tests" in item}
    if selected := select_parted_shard(weights, args.shard_index, args.shard_total, tests):
        print(*selected, sep="\n")
        return

    msg = f"No tests selected for shard {args.shard_index}/{args.shard_total}"
    raise SystemExit(msg)


if __name__ == "__main__":
    main()
