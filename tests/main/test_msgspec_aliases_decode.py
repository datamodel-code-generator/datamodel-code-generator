"""Write the type aliases of msgspec output so that msgspec decodes them where a caller or a default names them."""

from __future__ import annotations

import json
from contextlib import ExitStack
from typing import TYPE_CHECKING

import msgspec
import pytest

from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_package_module,
    run_main_and_assert,
    run_main_with_args,
)

if TYPE_CHECKING:
    from pathlib import Path

FOLDER = {"name": "a", "parent": {"name": "b"}, "children": [{"name": "c"}], "target": "d", "home": {"name": "e"}}
TAG = {"name": "a", "related": [{"name": "b"}]}
BOOK = {"author": {"books": [{}]}, "series": [{}, {}]}
NODE = {"name": "a", "children": [{"children": []}]}
SHIFT = [{"name": "a", "team": [{}, {}]}, {}]
PAGE = {"title": "a", "children": [{"links": [{"title": "b"}, "c", None]}], "featured": [{}]}
COMMENT = {"text": "a", "replies": [{"text": "b", "replies": None}, {"text": "c"}]}
MEMBER = {"name": "a", "reports": [{"name": "b"}, "lobby"]}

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
    "msgspec_limits_on_shared_lists": (
        ("", "Site", {"home": PAGE}, {"home": {"children": [PAGE] * 4}}),
        ("", "Page", {"authors": [{"name": "a", "pages": [PAGE]}]}, {"authors": []}),
        ("", "Page", PAGE, {"links": [PAGE, 1]}),
        ("", "Page", {"notes": [PAGE, [{"text": "a"}]]}, {"notes": [[{"page": PAGE}]]}),
        ("", "Person", {"name": "a", "pages": [PAGE] * 3}, {"name": "a", "pages": [{"featured": [PAGE] * 3}]}),
    ),
    "msgspec_limited_nullable_list": (
        ("", "Post", {"pinned": COMMENT}, {"pinned": {"text": "a", "replies": [COMMENT] * 3}}),
        ("", "Comment", COMMENT, {"text": "a", "replies": [{}]}),
    ),
    "msgspec_limited_list_of_a_model_named_any": (
        ("", "Status", {"details": [{"causes": [{"typeUrl": "a"}]}]}, {"details": [{"causes": [1]}]}),
        ("", "Any", {"causes": [{}, {}]}, {"causes": [{}] * 3}),
    ),
    "msgspec_limited_list_across_modules": (
        ("team", "Member", MEMBER, {"reports": ["attic"]}),
        ("team", "Member", {"reports": [MEMBER]}, {"reports": [MEMBER] * 3}),
    ),
    "msgspec_limited_lists_of_bound_names": (
        ("", "Invoice", {"amounts": ["1.5"]}, {"amounts": [{"units": 1}]}),
        ("", "Invoice", {"notices": []}, {"notices": [{"text": "a"}] * 3}),
    ),
    "shared_lists": (
        ("build", "Build", {"labels": ["a"], "owners": None}, {"labels": ["a"] * 6}),
        ("deploy", "Deploy", {"owners": ["a"], "stage": "b"}, {"owners": ["a"] * 3}),
    ),
    "lists_beside_an_unset_type": (
        ("export.export", "Export", {"labels": ["a"], "unset": "omit"}, {"labels": ["a"], "unset": "skip"}),
        ("query.query", "Query", {"labels": [], "unset": "null", "table": "a"}, {"labels": ["a"] * 6}),
    ),
    "shared_filter_with_an_unset_type": (
        ("export", "Export", {"filter": {"labels": ["a"]}}, {"filter": {"labels": ["a"] * 6}}),
        ("archive", "Archive", {"unset": "omit"}, {"unset": "skip"}),
    ),
    "shared_worker_in_a_union": (("office", "Office", {"union": {"name": "a"}}, {"union": {}}),),
    "list_beside_a_union": (
        ("", "Employee", {"skills": ["a"], "Union": "b"}, {"skills": ["a"] * 6}),
        ("", "Employee", {}, {"Union": 1}),
    ),
    "required_list": (("", "Release", {"reviewers": ["a"]}, {"reviewers": []}),),
}
"""The classes and aliases of the output of each input, by module, each with a valid and an invalid payload."""

DEFAULTED_LISTS_DATA_PATH = DATA_PATH / "msgspec_defaulted_lists"
SHARED_LISTS = DEFAULTED_LISTS_DATA_PATH / "shared_lists"
REQUIRED_LIST = DEFAULTED_LISTS_DATA_PATH / "required_list.json"
TREE_SCOPE = ["--reuse-model", "--reuse-scope", "tree"]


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
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limits_on_shared_lists.json",
            ["--disable-future-imports"],
            id="limits-without-future-imports",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limits_on_shared_lists.json",
            ["--disable-future-imports", "--keep-model-order", "--target-python-version", "3.11"],
            id="limits-in-model-order",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limited_nullable_list.json",
            ["--disable-future-imports", "--collapse-root-models", "--target-python-version", "3.11"],
            id="limit-in-a-class",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limited_nullable_list.json",
            ["--disable-future-imports", "--collapse-root-models", "--target-python-version", "3.12"],
            id="limit-in-a-class-beside-type-statements",
            marks=needs("type-statements"),
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limited_list_of_a_model_named_any.json", [], id="limited-named-any"
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "msgspec_limited_list_across_modules.yaml",
            ["--disable-future-imports"],
            id="limited-across-modules",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "msgspec_limited_lists_of_bound_names.json",
            ["--disable-future-imports", "--additional-imports", "decimal.Decimal"],
            id="limited-bound-names",
        ),
        pytest.param(SHARED_LISTS, TREE_SCOPE, id="shared-lists"),
        pytest.param(SHARED_LISTS, [*TREE_SCOPE, "--no-use-union-operator"], id="shared-lists-in-a-typing-union"),
        pytest.param(
            SHARED_LISTS,
            [*TREE_SCOPE, "--target-python-version", "3.14", "--preset", "standard-py314-20261225"],
            id="shared-lists-in-type-statements",
            marks=needs("type-statements"),
        ),
        pytest.param(
            DEFAULTED_LISTS_DATA_PATH / "lists_beside_an_unset_type",
            [*TREE_SCOPE, "--module-split-mode", "single"],
            id="shared-lists-beside-a-class-of-the-name",
        ),
        pytest.param(
            DEFAULTED_LISTS_DATA_PATH / "shared_filter_with_an_unset_type",
            [*TREE_SCOPE, "--target-python-version", "3.12"],
            id="shared-lists-beside-a-class-and-a-field-of-the-name",
            marks=needs("type-statements"),
        ),
        pytest.param(
            SHARED_LISTS, [*TREE_SCOPE, "--additional-imports", "msgspec.UnsetType"], id="shared-lists-with-the-import"
        ),
        pytest.param(
            SHARED_LISTS,
            [*TREE_SCOPE, "--custom-file-header", "from msgspec import UnsetType"],
            id="shared-lists-with-the-import-in-the-header",
        ),
        pytest.param(SHARED_LISTS, ["--no-use-union-operator"], id="lists-of-each-file"),
        pytest.param(
            DEFAULTED_LISTS_DATA_PATH / "list_beside_a_union.json",
            ["--no-use-union-operator"],
            id="list-beside-a-field-of-the-name",
        ),
        pytest.param(REQUIRED_LIST, [], id="required-list"),
        pytest.param(
            REQUIRED_LIST,
            ["--custom-file-header", "# Licensed under the European Union Public Licence 1.2"],
            id="required-list-under-a-header-that-mentions-the-name",
        ),
        pytest.param(
            REQUIRED_LIST,
            ["--custom-template-dir", str(DEFAULTED_LISTS_DATA_PATH / "templates")],
            id="required-list-in-a-template-without-the-name",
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

    An alias that narrows a list, or a class field that sets a limit of its own on it, writes the value of the list
    in its place. Where the statement runs before the class of the items, in a module without the future import or an
    alias kept in its place, the class is quoted there, and the Structs decode (#8492): the module failed to import.
    Where an additional import or a builtin binds each such name by then (``Decimal``, ``Warning``), the module imports
    and keeps its text.

    The alias of a list with a default and a size limit ends in ``UnsetType``. Its module imports that name, and the
    ``Union`` of ``--no-use-union-operator``, also where no field of the module does: in the shared module of
    ``--reuse-scope tree`` and beside required fields only. Beside a field of the name, which the class writes through
    an alias of the import, the type alias keeps the plain one. A module that has the name already, from its fields,
    from ``--additional-imports``, from an import in its header or as a class of the schema, keeps it, and an alias that
    a custom template writes gets no import.
    """
    cases = CASES[input_file.stem]
    package = tmp_path / "model"
    run_main_and_assert(
        input_path=input_file,
        output_path=package if cases[-1][0] else package.with_suffix(".py"),
        input_file_type="openapi" if input_file.is_relative_to(OPEN_API_DATA_PATH) else "jsonschema",
        extra_args=[
            *BUILTIN_NO_TS_ARGS,
            "--output-model-type",
            "msgspec.Struct",
            "--target-python-version",
            "3.10",
            *extra_args,
        ],
    )
    assert_output(_payload_lines(package, input_file), name="payloads")


@needs("type-statements")
def test_msgspec_class_named_union_keeps_its_name(tmp_path: Path) -> None:
    """Keep the name of a class ``Union`` whose module imports ``typing.Union`` for a field of that name.

    The import would rename the class after other modules import it by its name (``Office``). The alias of the list
    beside the class still names the class, so ``Worker`` does not decode.
    """
    input_path = DEFAULTED_LISTS_DATA_PATH / "shared_worker_in_a_union"
    package = tmp_path / "model"
    run_main_with_args([
        "--input",
        str(input_path),
        "--output",
        str(package),
        "--output-model-type",
        "msgspec.Struct",
        "--target-python-version",
        "3.12",
        "--no-use-union-operator",
        "--use-exact-imports",
        *TREE_SCOPE,
        *BUILTIN_NO_TS_ARGS,
    ])
    assert_output(_payload_lines(package, input_path), name="payloads")


def _payload_lines(package: Path, input_file: Path) -> str:
    """Return what each class and alias of ``CASES`` decodes its payloads to, one line each."""
    lines = []
    with ExitStack() as stack:
        for module_path, type_name, valid, invalid in CASES[input_file.stem]:
            model = getattr(stack.enter_context(_generated_package_module(package, module_path)), type_name)
            lines.extend(
                f"{module_path}.{type_name} {label}: {_decoded(model, payload)}\n"
                for label, payload in (("valid", valid), ("invalid", invalid))
            )
    return "".join(lines)


def _decoded(model: type[object], payload: object) -> str:
    """Return what the generated class or alias decodes a JSON document to, or why msgspec refuses it."""
    try:
        return repr(msgspec.json.decode(json.dumps(payload), type=model))
    except msgspec.ValidationError as error:
        return f"rejected, {error}"
