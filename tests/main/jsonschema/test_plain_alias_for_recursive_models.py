"""Type aliases of a model that names itself or names the alias, which Pydantic 2 can fail on.

Pydantic builds the schema of a ``TypeAliasType`` (or ``type`` statement) of a model that names itself for the first
model that uses it and refuses it in the next one, so the module fails to import or that model fails to validate
(#5269), also where the alias's value is another alias of the model (#7859). Where the model names the alias back,
Pydantic 2.11 to 2.13 can crash with a stack overflow as they build the model (#7673).
``--use-plain-alias-for-recursive-models`` writes such an alias as a plain ``TypeAlias``, an alias that the model names
back and the aliases of its chain right after the model; without it the output keeps its 0.89.0 bytes and a warning
names the alias, its class and the classes that use it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, assert_generated_model_json_validation, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

TWO_USERS = JSON_SCHEMA_DATA_PATH / "recursive_model_alias_two_users.json"
KEPT = JSON_SCHEMA_DATA_PATH / "recursive_model_alias_kept.json"
NAMED_BACK = JSON_SCHEMA_DATA_PATH / "recursive_model_alias_named_back.json"
NAMED_BACK_AFTER = JSON_SCHEMA_DATA_PATH / "recursive_model_alias_named_back_after.json"
OUTPUTS = {
    "pydantic-dataclass": (["--output-model-type", "pydantic_v2.dataclass"], "dataclass_type"),
    "base-model-type-alias": (["--output-model-type", "pydantic_v2.BaseModel", "--use-type-alias"], "model_type"),
}
"""The Pydantic outputs that write type aliases, with the error type a node that is no object gives."""
TARGETS = (
    pytest.param("3.10", id="3.10"),
    pytest.param(
        "3.12",
        id="3.12",
        marks=needs("type-statements"),
    ),
)


@pytest.mark.cli_doc(
    options=["--use-plain-alias-for-recursive-models"],
    option_description="""Write the type alias of a model that names itself as a plain alias in Pydantic output.

A type alias whose whole value is a model that names itself, such as `Alias = TypeAliasType("Alias", Node)` for
`Node.next: Node | None`, or an alias of that alias, is refused by Pydantic 2 in the second model that uses it: the
module fails to import (circular-reference-schema), or, where the alias carries metadata, that model fails to
validate. A model that names its own alias back (`Event.parents: list[EventRef]` for
`EventRef = TypeAliasType("EventRef", "Event")`), also through a chain of aliases, can crash Pydantic 2.11 to 2.13
with a stack overflow as they build it. With `--use-plain-alias-for-recursive-models` such an alias is written as
`Alias: TypeAlias = Node`, the model itself, which every model that uses it builds; an alias that the model names
back, and the aliases between it and the model, are written right after the model. The alias then has no entry of
its own in `model_json_schema()` `$defs`.""",
    input_schema="jsonschema/recursive_model_alias_two_users.json",
    cli_args=["--output-model-type", "pydantic_v2.dataclass", "--use-plain-alias-for-recursive-models"],
    golden_output=(
        "main/jsonschema/plain_alias_for_recursive_models/"
        "use_plain_alias_for_recursive_models[pydantic-dataclass-3.10].py"
    ),
    comparison_output=(
        "main/jsonschema/plain_alias_for_recursive_models/recursive_model_alias_warns[pydantic-dataclass].py"
    ),
)
@pytest.mark.parametrize("target_python_version", TARGETS)
@pytest.mark.parametrize("output", OUTPUTS)
def test_use_plain_alias_for_recursive_models(output_file: Path, output: str, target_python_version: str) -> None:
    """Write the aliases of a model that names itself as plain aliases, which both models that use them build.

    ``Alias``, ``Described`` and ``Solo`` are a ``$ref`` to ``Node``, whose ``next`` is a ``Node``; ``Described`` and
    ``Solo`` carry a description. ``A`` and ``B`` both use the first two, ``A`` alone ``Solo``, and ``B`` validates the
    nodes the schema describes.
    """
    run_main_and_assert(
        input_path=TWO_USERS,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *OUTPUTS[output][0],
            "--target-python-version",
            target_python_version,
            "--use-plain-alias-for-recursive-models",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"recursive_model_alias_two_users_{output.replace('-', '_')}_{target_python_version[2:]}",
        model_name="B",
        valid_json='{"n": {"next": {"next": null}}, "d": {"next": null}}',
        invalid_json='{"n": {"next": 1}}',
        expected_error_type=OUTPUTS[output][1],
    )


@pytest.mark.parametrize("output", OUTPUTS)
def test_recursive_model_alias_warns(output_file: Path, output: str, recwarn: pytest.WarningsRecorder) -> None:
    """Keep the 0.89.0 aliases without the option, and warn about each one that two classes use, not ``Solo``."""
    run_main_and_assert(
        input_path=TWO_USERS,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*OUTPUTS[output][0], "--formatters", "builtin", "--disable-timestamp"],
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        )
    )


@pytest.mark.parametrize("extra_args", [[], ["--use-plain-alias-for-recursive-models"]], ids=["default", "option"])
def test_recursive_model_alias_kept(output_file: Path, extra_args: list[str], recwarn: pytest.WarningsRecorder) -> None:
    """Keep the aliases that Pydantic builds for every model: of a container, of a union and of a plain model.

    ``Nodes`` and ``MaybeNode`` hold ``Node`` in a list and beside None, and ``LeafAlias`` is a model that does not
    name itself: the option changes none of them, and no warning names them. ``ChainAlias`` is a model, ``Chain``,
    that names the alias back: without the option a warning names it, and with it the alias is the plain
    ``ChainAlias: TypeAlias = Chain``, which ``Chain`` and the classes that use it build.
    """
    run_main_and_assert(
        input_path=KEPT,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            *extra_args,
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        ),
        name="warnings",
    )
    for model_name, valid_json in (
        ("B", '{"nodes": [{"next": null}], "maybe": null, "leaf": {"value": 1}, "chain": {"next": {}}}'),
        ("Chain", '{"next": {"next": {}}}'),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"recursive_model_alias_kept_{len(extra_args)}",
            model_name=model_name,
            valid_json=valid_json,
            invalid_json='{"leaf": {"value": "x"}}' if model_name == "B" else '{"next": 1}',
            expected_error_type="int_parsing" if model_name == "B" else "dataclass_type",
        )


@pytest.mark.parametrize("target_python_version", TARGETS)
@pytest.mark.parametrize("output", OUTPUTS)
def test_named_back_alias_plain(output_file: Path, output: str, target_python_version: str) -> None:
    """Write the aliases that their model names back, and the chains of aliases down to them, as plain aliases.

    ``Event`` names ``EventRef`` in a list, beside None, in a dict and in a union, and ``Described``, an alias with a
    description; ``Node`` names ``Ref3``, an alias of ``Ref2``, of ``Ref1``, of ``Node``; ``Leaf`` names ``Inner1``,
    whose alias ``Inner2`` the model does not name; ``Alias2`` is an alias of ``Alias``, of ``SelfNode``, which names
    itself (#7859). ``A`` and ``B`` use them all and ``RingRef``, which ``Ring`` names only through ``Link``. Each alias
    that a model names back and every alias between it and the model are written right after the model, so that each
    model builds; ``Inner2``, ``RingRef`` and the root alias ``Model`` keep their form.
    """
    run_main_and_assert(
        input_path=NAMED_BACK,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *OUTPUTS[output][0],
            "--target-python-version",
            target_python_version,
            "--use-plain-alias-for-recursive-models",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    module_name = f"recursive_model_alias_named_back_{output.replace('-', '_')}_{target_python_version[2:]}"
    for model_name, valid_json, invalid_json in (
        (
            "B",
            (
                '{"event": {"name": "e", "parents": [{"name": "p"}], "parent": null, "children": {"c": {"name": "c"}}, '
                '"either": "x", "described": {"name": "d"}}, "described": {"name": "f"}, "ref": {"value": 1, "next": '
                '{"value": 2}}, "inner": {"inner": {}}, "ring": {"link": {"ring": {}}}, "alias": {"next": {}}}'
            ),
            '{"ref": {"value": 1, "next": {"value": "x"}}}',
        ),
        (
            "Event",
            '{"name": "e", "parents": [{"name": "p", "either": {"name": "q"}}]}',
            '{"name": "e", "parents": [1]}',
        ),
        ("Node", '{"value": 1, "next": {"value": 2, "next": {"value": 3}}}', '{"value": 1, "next": {"value": "x"}}'),
        ("Model", '{"name": "e", "parent": {"name": "p"}}', '{"name": "e", "parents": [1]}'),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=module_name,
            model_name=model_name,
            valid_json=valid_json,
            invalid_json=invalid_json,
            expected_error_type=OUTPUTS[output][1] if model_name in {"Event", "Model"} else "int_parsing",
        )


@pytest.mark.parametrize("output", OUTPUTS)
def test_named_back_alias_after_its_class(output_file: Path, output: str) -> None:
    """Write the aliases that their model names back as the same schema does that lists them after the model."""
    for input_path in (NAMED_BACK, NAMED_BACK_AFTER):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                *OUTPUTS[output][0],
                "--use-plain-alias-for-recursive-models",
                "--formatters",
                "builtin",
                "--disable-timestamp",
            ],
            transform=lambda text: text.replace(NAMED_BACK_AFTER.name, NAMED_BACK.name),
            name="model",
        )


@pytest.mark.parametrize("output", OUTPUTS)
def test_named_back_alias_warns(output_file: Path, output: str, recwarn: pytest.WarningsRecorder) -> None:
    """Keep the aliases that their model names back without the option, and warn about each one.

    The warning names the aliases between the alias and its model and the other classes that use the alias or an
    alias of it, not ``Inner2`` and ``RingRef``; ``Alias2``, an alias of ``SelfNode`` through ``Alias``, takes the
    warning of an alias of a model that names itself.
    """
    run_main_and_assert(
        input_path=NAMED_BACK,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*OUTPUTS[output][0], "--formatters", "builtin", "--disable-timestamp"],
    )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        )
    )
