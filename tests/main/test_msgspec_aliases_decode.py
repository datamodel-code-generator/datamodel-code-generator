"""Write the type aliases of msgspec output so that msgspec decodes them where a caller or a default names them."""

from __future__ import annotations

import json
from contextlib import ExitStack
from typing import TYPE_CHECKING

import msgspec
import pytest

from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = {"name": "a", "parent": {"name": "b"}, "children": [{"name": "c"}], "target": "d", "home": {"name": "e"}}
TAG = {"name": "a", "related": [{"name": "b"}]}
BOOK = {"author": {"books": [{}]}, "series": [{}, {}]}
NODE = {"name": "a", "children": [{"children": []}]}
SHIFT = [{"name": "a", "team": [{}, {}]}, {}]

CASES = {
    "msgspec_aliases_of_a_later_model": (
        ("", "Model", FOLDER, {"name": 1}),
        ("", "FolderRef", FOLDER, {}),
        ("", "FolderList", [FOLDER], []),
        ("", "FolderOrName", FOLDER, 1),
        ("", "HomeFolder", FOLDER, {"home": {}}),
    ),
    "msgspec_default_of_another_modules_alias": (
        ("user", "User", {}, {"home": 1}),
        ("user", "User", {"home": {"parent": {"name": "a"}}}, {"home": {"name": 1}}),
        ("folders", "HomeFolder", {"name": "a"}, {"name": 1}),
    ),
    "msgspec_aliases_of_modules_in_a_cycle": (
        ("authors", "FirstBook", BOOK, {"author": 1}),
        ("authors", "BookList", [BOOK], []),
        ("authors", "Author", {"first": BOOK, "books": [BOOK]}, {"books": []}),
        ("books", "MainAuthor", {"first": BOOK}, {"first": 1}),
        ("books", "Series", [BOOK, {}], [BOOK]),
        ("books", "Book", BOOK, {"series": [BOOK]}),
    ),
    "msgspec_aliases_narrowing_another_modules_alias": (
        ("common", "Tags", [TAG], []),
        ("search", "SomeTags", [TAG] * 4, [TAG]),
        ("users", "ManyTags", [TAG] * 3, [TAG] * 2),
        ("users", "ManyTags", [TAG] * 4, [TAG] * 5),
        ("users", "AdultAge", 18, 17),
        ("users", "OptionalAge", None, 201),
        ("users", "LongCode", "abcd", "abc"),
        ("users", "LongCode", "aaaa", "bcde"),
        (
            "users",
            "User",
            {"tags": [TAG] * 3, "age": 200, "otherAge": None, "code": "abcd"},
            {"tags": [TAG] * 2},
        ),
    ),
    "msgspec_alias_narrowing_an_alias_of_another_file": (
        ("lists.items", "Items", [{"name": "a"}] * 3, [{}] * 4),
        ("stock.top_items", "TopItems", [{"name": "a"}] * 2, [{}] * 3),
        ("stock.first_items", "FirstItems", [{"name": "a"}], [{}] * 2),
    ),
    "msgspec_limited_child_list": (
        ("", "Children", [NODE] * 2, [NODE] * 3),
        ("", "Node", NODE, {"children": [{}] * 3}),
        ("", "NodeList", [NODE] * 3, [NODE] * 4),
    ),
    "msgspec_alias_of_a_model_named_any": (
        ("", "Any", {"typeUrl": "a", "cause": None}, {"value": 1}),
        ("", "Any", {"cause": {"cause": None}}, {"cause": []}),
        ("", "Status", {"detail": None}, {"detail": {"cause": 1}}),
        ("", "Status", {"reason": [{"reason": None}]}, {"reason": 1}),
    ),
    "msgspec_aliases_of_a_collapsed_list": (("", "TopCategories", [{"children": [{}] * 3}] * 2, [{}] * 3),),
    "msgspec_working_alias_before_the_alias_it_narrows": (
        ("", "Worker", {"team": SHIFT}, {"team": [{}]}),
        ("", "Team", SHIFT, [{}]),
        ("", "Pair", SHIFT, [{}] * 3),
    ),
}
"""The classes and aliases of the output of each input, by module, each with a valid and an invalid payload."""


@pytest.mark.parametrize(
    ("input_file", "extra_args"),
    [
        pytest.param(JSON_SCHEMA_DATA_PATH / "msgspec_aliases_of_a_later_model.json", [], id="later-model"),
        pytest.param(JSON_SCHEMA_DATA_PATH / "msgspec_default_of_another_modules_alias", [], id="default"),
        pytest.param(JSON_SCHEMA_DATA_PATH / "msgspec_aliases_of_modules_in_a_cycle", [], id="module-cycle"),
        pytest.param(OPEN_API_DATA_PATH / "msgspec_aliases_narrowing_another_modules_alias.yaml", [], id="narrowed"),
        pytest.param(
            OPEN_API_DATA_PATH / "msgspec_alias_narrowing_an_alias_of_another_file.yaml",
            ["--module-split-mode", "single"],
            id="narrowed-in-split-files",
        ),
        pytest.param(JSON_SCHEMA_DATA_PATH / "msgspec_alias_of_a_model_named_any.json", [], id="named-any"),
        pytest.param(OPEN_API_DATA_PATH / "msgspec_limited_child_list.yaml", [], id="limited-children"),
        pytest.param(
            OPEN_API_DATA_PATH / "msgspec_aliases_of_a_collapsed_list.yaml", ["--collapse-root-models"], id="collapsed"
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "msgspec_working_alias_before_the_alias_it_narrows.yaml", [], id="kept-in-place"
        ),
    ],
)
def test_msgspec_aliases_decode(tmp_path: Path, input_file: Path, extra_args: list[str]) -> None:
    """Write a plain alias after the model it names, unquoted, and one ``Meta`` for a chain across modules.

    msgspec takes an alias as the value it is at runtime: it refused ``FolderRef: TypeAlias = "Folder"`` as a type,
    alone and where a default of another module is converted to it, and ``Annotated[a.Tags, Meta(min_length=2)]`` over
    an alias that sets ``min_length`` too. A split module imports the models the end of such a chain names. The root
    alias of a recursive schema (``Model``) decodes as its class does. An alias that already names no later model in its
    text (``Team``, written as the value of the later ``Pair``) keeps its place, and so do one of a class named
    ``Any``, which decodes null only while it quotes that name, and the aliases it names (``Items``).
    """
    cases = CASES[input_file.stem]
    package = tmp_path / "model"
    run_main_and_assert(
        input_path=input_file,
        output_path=package if cases[-1][0] else package.with_suffix(".py"),
        input_file_type="jsonschema" if input_file.is_relative_to(JSON_SCHEMA_DATA_PATH) else "openapi",
        extra_args=[
            *BUILTIN_NO_TS_ARGS,
            "--output-model-type",
            "msgspec.Struct",
            "--target-python-version",
            "3.10",
            *extra_args,
        ],
    )
    lines = []
    with ExitStack() as stack:
        for module_path, type_name, valid, invalid in cases:
            model = getattr(stack.enter_context(_generated_package_module(package, module_path)), type_name)
            lines.extend(
                f"{module_path}.{type_name} {label}: {_decoded(model, payload)}\n"
                for label, payload in (("valid", valid), ("invalid", invalid))
            )
    assert_output("".join(lines), name="payloads")


def _decoded(model: type[object], payload: object) -> str:
    """Return what the generated class or alias decodes a JSON document to, or why msgspec refuses it."""
    try:
        return repr(msgspec.json.decode(json.dumps(payload), type=model))
    except msgspec.ValidationError as error:
        return f"rejected, {error}"
