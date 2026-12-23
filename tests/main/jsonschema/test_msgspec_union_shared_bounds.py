"""Keep on a msgspec union the constraints every member of one type implies, and on an alias those it names."""

from __future__ import annotations

import json
import subprocess
import sys
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any

import msgspec
import pytest
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaValidationError

from tests.capabilities import needs
from tests.conftest import assert_output, capture_warnings
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_union_shared_bounds.json"
PAYLOADS = DATA_PATH / "payloads" / "msgspec_union_shared_bounds.json"
CHAIN_INPUT = JSON_SCHEMA_DATA_PATH / "msgspec_alias_chain_meta.json"
CHAIN_PAYLOADS = DATA_PATH / "payloads" / "msgspec_alias_chain_meta.json"
TUPLE_DATA_PATH = DATA_PATH / "msgspec_tuple_unions"
TUPLE_OPTIONS = ("--use-tuple-for-closed-arrays", "--use-tuple-for-fixed-length-arrays")
DECODE_SCRIPT = """
import importlib, json, sys

import msgspec

if sys.platform == "linux":
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
directory, module, model = sys.argv[1:]
sys.path.insert(0, directory)
decoder = msgspec.json.Decoder(getattr(importlib.import_module(module), model))
for field, value in json.load(sys.stdin):
    document = json.dumps({field: value})
    try:
        print(f"{document}: {getattr(decoder.decode(document), field)!r}")
    except msgspec.ValidationError:
        print(f"{document}: rejected")
"""
"""Decode documents read from stdin with a model, in a process of its own that a crash of msgspec ends alone."""
OPTION_SETS = {
    "default": (),
    "no_use_annotated": ("--no-use-annotated",),
    "collapse_root_models": ("--collapse-root-models",),
    "read_bounds_exactly": ("--read-msgspec-union-bounds-exactly",),
}


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_union_shared_bounds(output_file: Path, option_set: str) -> None:
    """Write the constraints every member of a union of one type implies, also where no member writes just them.

    msgspec checks every member of one type against the constraints of all of them, so a union of differently
    constrained strings or integers was written without any (#4756, #6267) and accepted "abcd" for
    `str 2..3 | str <=3 ^a` and 0 for `int 1..5 | int >=7`. The union keeps `max_length=3` and `ge=1` now, which every
    member implies. A float member also counts the integers and the Decimal numbers msgspec decodes as a float: a
    Decimal member, which takes no Meta bound, keeps the floats unbounded (-0.5), and an integer member at least -5
    keeps -1.0. An int member beside a float or Decimal member stays without them, as before, and so does a member
    beside a Literal of its type. Every valid payload decodes under every option set; the invalid ones record whether
    the model rejects them.
    """
    warned, verdicts = _generate_and_decode(output_file, INPUT, PAYLOADS, "Bounds", OPTION_SETS[option_set])
    assert_output("".join(f"{message}\n" for message in warned if "union" in message), name="warnings")
    assert_output(verdicts, name="invalid")


@pytest.mark.parametrize(
    "option_set",
    [
        pytest.param((), id="default"),
        pytest.param(("--collapse-root-models",), id="collapse_root_models"),
        pytest.param(
            ("--preset", "standard-py314-20261216", "--target-python-version", "3.14"),
            id="preset",
            marks=needs("native-deferred-annotations"),
        ),
    ],
)
def test_msgspec_alias_chain_meta(output_file: Path, option_set: tuple[str, ...]) -> None:
    """Join the constraints of an alias and of the aliases it names where both set one, instead of two ``Meta``.

    ``Longer`` is ``anyOf: [Short]`` with ``minLength: 3`` beside it and ``Short`` has ``minLength: 2``: it was written
    ``Annotated[Short, Meta(min_length=3)]``, which msgspec refuses to decode ("Multiple Meta annotations setting
    min_length"), and so is every Struct that uses it. Such an alias now writes the type the chain ends in with one
    ``Meta`` holding the tighter bound or length, both patterns joined and the least common multiple, also two aliases
    down, beside None, as an array item and as a map value. ``Bounded`` sets another keyword than ``Short`` and keeps
    naming it. ``WordOnly`` keeps its own pattern where no pattern joins the lookbehind of ``Word``, with a warning.
    Every valid payload decodes; the invalid ones record whether the model rejects them.
    """
    warned, verdicts = _generate_and_decode(output_file, CHAIN_INPUT, CHAIN_PAYLOADS, "Model", option_set)
    assert_output("".join(f"{message}\n" for message in warned), name="warnings")
    assert_output(verdicts, name="invalid")


TUPLE_OPTION_SETS = {
    "tuples": TUPLE_OPTIONS,
    "collapse_root_models": (*TUPLE_OPTIONS, "--collapse-root-models"),
    "reuse_model": (*TUPLE_OPTIONS, "--reuse-model"),
    "fixed_items": (*TUPLE_OPTIONS, "--use-tuple-for-fixed-items"),
    "lists": (),
}


@pytest.mark.parametrize(
    ("document", "option_set"),
    [
        *(pytest.param("msgspec_fixed_tuple_unions", options, id=name) for name, options in TUPLE_OPTION_SETS.items()),
        *(
            pytest.param("msgspec_kept_tuple_aliases", options, id=f"kept_aliases-{name}")
            for name, options in TUPLE_OPTION_SETS.items()
        ),
    ],
)
def test_msgspec_fixed_tuple_unions(output_file: Path, document: str, option_set: tuple[str, ...]) -> None:
    """Write no number bound and no length in a union with a fixed tuple, where msgspec crashes on them.

    A decoder of ``tuple[str, int] | Annotated[int, Meta(ge=1)]`` ended the interpreter with a segmentation fault at the
    next garbage collection or array it read. The union writes the member as ``int`` now, with a warning that names
    ``ge=1``: the tuple still checks each position and 0 decodes. A pattern and a description stay, and so does the
    bound of an alias of one member where it is used alone (``same_member_alone``, ``same_map_alone``). The ``kept_*``
    and ``equal_*_beside_any`` unions decoded before and are written as before: with a pattern, without a bound, with
    ``Any`` or inside a union with it, and with a list, which is also what every array is without the tuple options.
    ``TagValue`` crashed with ``Tag`` as written, so it loses its own bounds too and reads each member.
    msgspec takes a constraint for the size of the tuple where the union has more constraints than the tuple has items
    (the last ``kept_*``): it crashes on 1 (``single_or_count``) and on a number above 0
    (``nothing_or_ratio``), but not where it stores 0 or less, as for ``ge=0``, ``gt=-1``, ``lt=1`` and ``ge=-5``. It
    then reads the other members, but no tuple with items. A union in a union (``kept_percent_or_inner_union``) is
    read as one with it.

    An alias that a union written as before names stays as well, and crashes msgspec when it is decoded alone
    (``kept_aliases``): ``Position`` does, so ``position`` writes its members out, and so does ``positions`` in both of
    its places, but ``Offset`` holds a third constraint and decodes.
    """
    input_path = TUPLE_DATA_PATH / f"{document}.json"
    with capture_warnings(UserWarning) as recorded_warnings:
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "msgspec.Struct", *BUILTIN_NO_TS_ARGS, *option_set],
        )
    assert_output("".join(f"{warning.message}\n" for warning in recorded_warnings), name="warnings")
    payloads = json.loads((TUPLE_DATA_PATH / "payloads.json").read_text(encoding="utf-8"))
    schema = json.loads(input_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    for kind in ("valid", "invalid"):
        documents = [(field, value) for field in schema["properties"] for value in payloads[kind].get(field, ())]
        for field, value in documents:
            with nullcontext() if kind == "valid" else pytest.raises(SchemaValidationError):
                validator.validate({field: value})
        assert_output(_decoded(output_file.parent, output_file.stem, "TupleUnions", documents), name=kind)


def test_msgspec_refused_tuple_unions(output_file: Path) -> None:
    """Leave a union with a fixed tuple as written where msgspec refuses the type instead of crashing on it.

    msgspec takes one array, one str-like member and one map in a union, no Enum with a null member and no alias that
    names itself, so ``path``, ``padding``, ``color``, ``settings``, ``level`` and ``Tree`` keep their constraints and
    are warned about as before. ``Size`` crashed, and loses its bound.
    """
    with capture_warnings(UserWarning) as recorded_warnings:
        run_main_and_assert(
            input_path=TUPLE_DATA_PATH / "msgspec_refused_tuple_unions.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "msgspec.Struct", *BUILTIN_NO_TS_ARGS, *TUPLE_OPTIONS],
        )
    assert_output("".join(f"{warning.message}\n" for warning in recorded_warnings), name="warnings")


def test_msgspec_fixed_tuple_unions_modular(output_dir: Path) -> None:
    """Import what a member written out of an alias of another module names, where a tuple takes its bounds away.

    ``b.Box.spread`` spreads ``a.ItemsOrPositive`` beside a fixed tuple, so it writes the map of ``a.Items`` without
    its ``min_length`` and names ``a.Item`` itself; ``kept_alone`` names the alias, which keeps its constraints.
    """
    with capture_warnings(UserWarning) as recorded_warnings:
        run_main_and_assert(
            input_path=TUPLE_DATA_PATH / "msgspec_fixed_tuple_unions_modular.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=["--output-model-type", "msgspec.Struct", *BUILTIN_NO_TS_ARGS, *TUPLE_OPTIONS],
        )
    assert_output("".join(f"{warning.message}\n" for warning in recorded_warnings), name="warnings")
    item, pair = {"name": "x"}, [{"name": "x"}, 1]
    documents = [
        *(("size", value) for value in (pair, 0, [{}, 1])),
        *(("spread", value) for value in (pair, {"y": item}, {}, 0, {"y": 1})),
        *(("kept_alone", value) for value in ({"y": item}, 1, {}, 0)),
    ]
    assert_output(_decoded(output_dir.parent, f"{output_dir.name}.b", "Box", documents), name="decoded")


def test_msgspec_alias_chain_meta_modular(output_dir: Path) -> None:
    """Keep an alias that narrows an alias of another module as written, so that its module still imports.

    ``b.More`` narrows ``a.Items``, a list of ``a.Item``, with a ``maxItems`` of its own. Writing the list the chain
    ends in into module ``b`` would name ``Item``, which module ``b`` does not import, and fail every model of ``b`` at
    import: ``More`` keeps naming ``a.Items``, and ``b.Other`` imports and decodes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_alias_chain_meta_modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--output-model-type", "msgspec.Struct", *BUILTIN_NO_TS_ARGS],
    )
    with _generated_package_module(output_dir, "b") as module:
        msgspec.json.decode(json.dumps({"items": [{"name": "x"}]}), type=module.Other)
        assert_output(f"{_verdict(module.Other, {'items': []})}\n", name="invalid")


def _decoded(directory: Path, module: str, model_name: str, documents: Sequence[tuple[str, object]]) -> str:
    """Return what a model decodes each value of a field as, from a child process that may crash (DECODE_SCRIPT)."""
    return subprocess.run(
        [sys.executable, "-c", DECODE_SCRIPT, str(directory), module, model_name],
        input=json.dumps(documents),
        capture_output=True,
        check=True,
        text=True,
        timeout=60,
    ).stdout


def _generate_and_decode(
    output_file: Path, input_path: Path, payloads_path: Path, model_name: str, option_set: tuple[str, ...]
) -> tuple[list[str], str]:
    """Generate msgspec models, decode every valid payload, and return the warnings and the invalid payloads' verdicts.

    Each payload is checked against the schema first: the valid ones must pass, the invalid ones must fail.
    """
    with capture_warnings() as recorded_warnings:
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "msgspec.Struct", *BUILTIN_NO_TS_ARGS, *option_set],
        )
    payloads = json.loads(payloads_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(json.loads(input_path.read_text(encoding="utf-8")))
    with _generated_model(output_file, f"{input_path.stem}_model", model_name) as model:
        for field_name, values in payloads["valid"].items():
            for value in values:
                validator.validate({field_name: value})
                msgspec.json.decode(json.dumps({field_name: value}), type=model)
        verdicts = []
        for field_name, values in payloads["invalid"].items():
            for value in values:
                with pytest.raises(SchemaValidationError):
                    validator.validate({field_name: value})
                verdicts.append(f"{field_name} {json.dumps(value)}: {_verdict(model, {field_name: value})}\n")
    return [str(warning.message) for warning in recorded_warnings], "".join(verdicts)


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a JSON document."""
    try:
        msgspec.json.decode(json.dumps(document), type=model)
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
