"""Keep the annotations of an allOf member that writes only annotations, opt-in."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pydantic
import pytest

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH, _generated_model, run_main_case

if TYPE_CHECKING:
    from pathlib import Path

DATA = OPEN_API_DATA_PATH / "allof_member_annotations"
DEFAULTS = JSON_SCHEMA_DATA_PATH / "allof_member_defaults"
OPTION = "--keep-allof-member-annotations"
ONE_MEMBER = "--read-one-member-combinators-as-their-member"
OPTION_SETS = {"released": (), "kept": (OPTION,)}
COMMON_ARGS = ("--formatters", "builtin", "--disable-timestamp")
PYDANTIC = ("--output-model-type", "pydantic_v2.BaseModel")
REQUEST_RESPONSE = ("--read-only-write-only-model-type", "request-response")
WITNESS_ARG_SETS = {
    "default": PYDANTIC,
    "member": (*PYDANTIC, ONE_MEMBER),
    "request-response": (*PYDANTIC, *REQUEST_RESPONSE),
    "request-response-member": (*PYDANTIC, *REQUEST_RESPONSE, ONE_MEMBER),
    "msgspec-member": ("--output-model-type", "msgspec.Struct", ONE_MEMBER),
}
SHAPE_ARG_SETS = {"default": (), "member": (ONE_MEMBER,)}
DEFAULT_ARG_SETS = {"plain": (), "member": (ONE_MEMBER,)}


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Keep what an allOf member that writes only annotations says about the allOf.

OpenAPI 3.0 ignores the keywords beside a `$ref`, so a document describes a referenced property, gives it a default or
marks it read-only with an allOf of the `$ref` and a member that writes only that annotation:
`allOf: [{$ref: Id}, {description: The owner.}]`. Where the allOf is read as its one member or as a reference such a
member is not read, so the description, the default, `readOnly` and `writeOnly` are lost, also under
`--read-one-member-combinators-as-their-member` and the presets that set it. With this option the member's
`description`, `default`, `examples`, `example`, `deprecated`, `readOnly` and `writeOnly` are read as if they were
written on the allOf, where the allOf does not write them itself. A `default` written this way is the field's default,
validated as one written on the allOf is, and `readOnly` or `writeOnly` split request and response models. The member
still counts as a member of its allOf, so the option does not change which kind of class is written for the allOf: an
allOf that copies a referenced enum still copies it. A member with a `$ref` or with any other keyword is not read this
way. Without the option the output is unchanged, as in 0.115.0.""",
    input_schema="openapi/allof_member_annotations/api.yaml",
    cli_args=["--output-model-type", "pydantic_v2.BaseModel", ONE_MEMBER, OPTION],
    golden_output="main/openapi/allof_member_annotations/allof_member_annotations[member-kept].py",
    comparison_output="main/openapi/allof_member_annotations/allof_member_annotations[member-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", WITNESS_ARG_SETS)
def test_allof_member_annotations(output_file: Path, arg_set: str, option_set: str) -> None:
    """Read an allOf member that writes only annotations as annotations of the allOf (#8362, #8363, #8365, #8367).

    ``Item.owner``, ``color`` and ``keeper`` reference a string, an enum and an object beside a member that writes only
    a description; with the option each carries it, as ``owner_site`` does where the allOf writes it itself.
    ``OwnerId`` and ``NonNegativeIntegerDefault0`` are named schemas of the same form: under
    --read-one-member-combinators-as-their-member they lose the description and the default without the option, and
    ``Item.min_length`` with them. ``Pet.id`` and ``Pet.token`` are marked read-only and write-only by a member: under
    --read-only-write-only-model-type request-response with --read-one-member-combinators-as-their-member only the
    option splits ``Pet`` into ``PetRequest`` and ``PetResponse``, as it is split without that option.
    """
    run_main_case(
        output_file,
        DATA / "api.yaml",
        "openapi",
        [*WITNESS_ARG_SETS[arg_set], *COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", SHAPE_ARG_SETS)
def test_allof_member_annotations_at_each_site(output_file: Path, arg_set: str, option_set: str) -> None:
    """Read the members at every target and position an allOf site is read at, and leave the others alone.

    ``Holder.code``, ``kind``, ``codes`` and ``shape`` reference a string, an enum, an array and an object, and
    ``CodeAlias``, ``KindAlias``, ``CodesAlias`` and ``ShapeAlias`` are named schemas of the same members; ``bounded``
    has a value member beside the annotation member. ``by_key``, ``by_pattern`` and ``listed`` put the form in a map
    value, a pattern property value and an array item, and the operations in a path parameter, a parameter's content,
    a request body and a response body. ``CodeAlias`` and the request body have an ``examples`` member, whose list is
    written once where the site is merged with its members. A member that writes a ``$ref`` (``ref_member``) or another
    keyword (``keyword_member``, and ``rule_member``, whose annotations are those of its ``not``) is not read, nor a
    boolean member (``boolean_member``); the site's own annotation wins (``own_wins``, ``own_and_member``, whose member
    still gives the default) and of two members the first that writes a keyword gives it (``first_wins``).

    ``NestedAlias``, ``nested_default``, ``nested_ref`` and ``nested_in_one_of`` write the member in the allOf of a
    one-member combinator, and ``bounded_alias`` in the referenced ``CodeAlias``, whose allOf is merged with the bound
    beside it: --read-one-member-combinators-as-their-member reads these sites step by step, and the option lays the
    annotations of each step's members, after those the site writes itself (``nested_own_wins``).
    """
    run_main_case(
        output_file,
        DATA / "shapes.yaml",
        "openapi",
        [
            *PYDANTIC,
            *("--openapi-scopes", "schemas", "paths", "parameters", "--include-path-parameters"),
            *SHAPE_ARG_SETS[arg_set],
            *COMMON_ARGS,
            *OPTION_SETS[option_set],
        ],
    )


@pytest.mark.parametrize("arg_set", DEFAULT_ARG_SETS)
def test_allof_member_default_is_the_default_of_the_allof(tmp_path: Path, arg_set: str) -> None:
    """Give a ``default`` an allOf member writes to the allOf, as the same default written on the allOf (#8367).

    ``positiveIntegerDefault0`` is the draft-04 meta-schema's ``allOf: [{$ref: positiveInteger}, {default: 0}]``, a
    default its target admits; ``contentType`` gives an object reference the string default ``json``, which it does not
    admit. With the option both are generated as ``allof/schema.json`` writes them on the allOf, so the two runs are one
    output (``model``), and ``Limits.model_validate({})`` rejects the unfit default there as it does today for the
    default written on the allOf. Without the option the member is not read (``released``), and under
    --read-one-member-combinators-as-their-member ``minLength`` loses its default too.
    """
    args = [*PYDANTIC, *DEFAULT_ARG_SETS[arg_set], *COMMON_ARGS]
    verdicts = ""
    for run, folder, options, name in (
        ("released", "member", (), "released"),
        ("kept", "member", (OPTION,), "model"),
        ("allof", "allof", (), "model"),
    ):
        output_path = tmp_path / f"{run}.py"
        run_main_case(output_path, DEFAULTS / folder / "schema.json", "jsonschema", [*args, *options], name=name)
        verdicts += f"{run}: {_empty_document_verdict(output_path, f'allof_member_defaults_{run}')}\n"
    assert_output(verdicts, name="verdicts")


def _empty_document_verdict(output_path: Path, module_name: str) -> str:
    """Return what the generated ``Limits`` does with ``{}``: the values it reads, or the errors it raises."""
    with _generated_model(output_path, module_name, "Limits") as model:
        try:
            parsed = model.model_validate({})
        except pydantic.ValidationError as error:
            errors = (f"{'.'.join(map(str, item['loc']))}: {item['type']}" for item in error.errors())
            return "rejected " + ", ".join(errors)
        return f"accepted {parsed.model_dump(mode='json')}"
