"""Write a property whose object default lacks required fields of its model without that default."""

from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING, Any

import msgspec
import pydantic
import pytest

from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    run_main_case,
)

if TYPE_CHECKING:
    from pathlib import Path

INPUT = OPEN_API_DATA_PATH / "incomplete_model_defaults.yaml"
STRIP_DEFAULT_NONE_INPUT = OPEN_API_DATA_PATH / "incomplete_model_defaults_strip_default_none.yaml"
PAYLOADS = DATA_PATH / "payloads" / "incomplete_model_defaults.json"
OPTION_SETS = {
    "released": (),
    "omit": ("--omit-incomplete-model-defaults",),
    "omit_strict_nullable": ("--omit-incomplete-model-defaults", "--strict-nullable"),
}
DECODED_OUTPUTS = ("pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct")
"""The outputs that validate or convert an object default, and the outputs whose payloads the test decodes."""
WARNING = r"^The defaults? of .* lacks? required fields of"


@pytest.mark.cli_doc(
    options=["--omit-incomplete-model-defaults"],
    option_description="""Write a property whose object default lacks required fields of its model without that default.

A JSON Schema `default` is an annotation that is not validated, so a schema can give a property an object default that
its own model rejects, such as `default: {}` on a property whose model has required fields (the Kubernetes specs do
this throughout). The generated model validates that default (`Field({}, validate_default=True)`, msgspec `convert`),
so valid input that leaves the property out fails. With this option such a property is written without the default
(`spec: PodSpec | None = None`), as if the schema gave none, so that input is valid.""",
    input_schema="openapi/incomplete_model_defaults.yaml",
    cli_args=["--omit-incomplete-model-defaults"],
    golden_output="main/openapi/incomplete_model_defaults/incomplete_model_defaults[pydantic_v2-omit].py",
    comparison_output="main/openapi/incomplete_model_defaults/incomplete_model_defaults[pydantic_v2-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize(
    "output_model_type",
    ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "dataclasses.dataclass", "msgspec.Struct", "typing.TypedDict"],
    ids=["pydantic_v2", "pydantic_v2_dataclass", "dataclass", "msgspec", "typed_dict"],
)
def test_incomplete_model_defaults(output_file: Path, output_model_type: str, option_set: str) -> None:
    """Leave out under the option an object default that lacks required fields of its model (#4828).

    Without it a property whose default lacks a required field of its model, its own or a base's, is written with
    that default, as in 0.90.0, and the outputs that validate it, Pydantic and msgspec, reject input that leaves the
    property out, which one warning names with each such property. With it such a property is written as one without a
    default; a complete default, a map default, a default of a root model and one of a union stay. Every valid payload
    decodes under the option and every other invalid one is rejected under every option set; a null for such a property
    decodes where its type admits None.

    Under ``--strict-nullable``, which reads a property with a default as not null and one without as optional, the
    property takes the form of one without a default too, ``PodSpec | None = None`` (#6551); it was written
    ``PodSpec = None``, whose type left out the None of its default.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.filterwarnings("always", WARNING, UserWarning)
        run_main_case(
            output_file,
            INPUT,
            "openapi",
            [
                *("--output-model-type", output_model_type, "--formatters", "builtin", "--disable-timestamp"),
                *OPTION_SETS[option_set],
            ],
        )
    assert_output("".join(f"{warning.message}\n" for warning in caught), name="warnings")
    if output_model_type not in DECODED_OUTPUTS:
        return
    payloads = json.loads(PAYLOADS.read_text())
    documents = [
        *((f"valid {json.dumps(payload)}", payload) for payload in payloads["valid"]),
        *((f"invalid {json.dumps(payload)}", payload) for payload in payloads["invalid"]),
    ]
    with _generated_model(output_file, "incomplete_model_defaults_model", "PodTemplateSpec") as model:
        assert_output(
            "".join(f"{label}: {_verdict(model, document)}\n" for label, document in documents), name="payloads"
        )


@pytest.mark.parametrize(
    ("output_model_type", "nullability"),
    [
        ("dataclasses.dataclass", ()),
        ("pydantic_v2.dataclass", ()),
        ("dataclasses.dataclass", ("--strict-nullable",)),
        ("pydantic_v2.dataclass", ("--strict-nullable",)),
    ],
    ids=[
        "dataclasses.dataclass",
        "pydantic_v2.dataclass",
        "dataclasses.dataclass-strict_nullable",
        "pydantic_v2.dataclass-strict_nullable",
    ],
)
def test_incomplete_model_defaults_strip_default_none(
    output_file: Path, output_model_type: str, nullability: tuple[str, ...]
) -> None:
    """Place a left-out default under ``--strip-default-none`` as a property without a default in a dataclass.

    The option writes ``spec`` without its default, which ``--strip-default-none`` writes as no default at all, so it
    precedes the defaulted ``priority`` in the constructor, as 0.90.0 orders such a property without a default. It
    followed ``priority`` before, and the module failed to import (``non-default argument 'spec' follows default
    argument``). Under ``--strict-nullable`` it is the optional ``spec: Spec | None`` of a property without a default
    (#6551), not ``spec: Spec``.
    """
    run_main_case(
        output_file,
        STRIP_DEFAULT_NONE_INPUT,
        "openapi",
        [
            *("--output-model-type", output_model_type, "--formatters", "builtin", "--disable-timestamp"),
            *("--omit-incomplete-model-defaults", "--strip-default-none", *nullability),
        ],
        force_exec_validation=True,
    )


def test_incomplete_model_defaults_strict_nullable_inherited(output_file: Path) -> None:
    """Write an inherited property without its incomplete object default as one without a default (#6551).

    Under ``--allof-merge-mode all`` the child's ``spec``, which only adds a description, inherits the default ``{}``
    that lacks ``containers`` of ``PodSpec`` and is written ``PodSpec | None``, as its base's ``spec`` is under
    ``--strict-nullable``. The child's ``kind`` narrows the type of the base's, which admits null, and is required, so
    it is written as without the option. The child's ``template`` gives ``PodSpec`` such a default with ``type:
    object``, which drops the base's null, and is written ``PodSpec | None = None``, as without the default; it was
    ``PodSpec = None``.
    """
    run_main_case(
        output_file,
        JSON_SCHEMA_DATA_PATH / "incomplete_model_defaults_inherited.json",
        "jsonschema",
        [*BUILTIN_NO_TS_ARGS, "--allof-merge-mode", "all", "--omit-incomplete-model-defaults", "--strict-nullable"],
    )


@pytest.mark.parametrize("option_set", ["released", "omit"])
@pytest.mark.parametrize("limit", [{"unit": "GB", "disk": 20}, {"disk": 20}], ids=["complete", "incomplete"])
def test_incomplete_model_defaults_typed_extras(
    tmp_path: Path, output_file: Path, limit: dict[str, object], option_set: str
) -> None:
    """Name no typed extras in the warning about object defaults that lack required fields (#8392).

    A model with typed ``additionalProperties`` declares ``__pydantic_extra__``, which no default gives. A default that
    gives every required property is complete, so nothing warns; one of ``limit`` without its required ``unit`` still
    warns, and names ``unit`` alone. The option still leaves out every default of such a model, as it did when it was
    released.
    """
    schema = json.loads((JSON_SCHEMA_DATA_PATH / "incomplete_model_defaults_typed_extras.json").read_text())
    schema["properties"]["limit"]["default"] = limit
    input_file = tmp_path / "incomplete_model_defaults_typed_extras.json"
    input_file.write_text(json.dumps(schema))
    with warnings.catch_warnings(record=True) as caught:
        warnings.filterwarnings("always", WARNING, UserWarning)
        run_main_case(output_file, input_file, "jsonschema", [*BUILTIN_NO_TS_ARGS, *OPTION_SETS[option_set]])
    assert_output("".join(f"{warning.message}\n" for warning in caught), name="warnings")
    payloads = ({"limit": {"unit": "MB"}}, {"limit": {"unit": "MB", "disk": 1}, "quota": {"disk": 2}}, {})
    with _generated_model(output_file, "incomplete_model_defaults_typed_extras_model", "Service") as model:
        assert_output(
            "".join(f"{json.dumps(payload)}: {_parsed(model, payload)}\n" for payload in payloads), name="payloads"
        )


def _parsed(model: type[pydantic.BaseModel], document: object) -> str:
    """Return what the generated Pydantic model reads of a document."""
    return repr(model.model_validate(document)) if _verdict(model, document) == "accepted" else "rejected"


def _verdict(model: Any, document: object) -> str:
    """Return whether the generated model decodes a document."""
    try:
        if isinstance(model, type) and issubclass(model, msgspec.Struct):
            msgspec.convert(document, model)
        else:
            pydantic.TypeAdapter(model).validate_python(document)
    except (msgspec.ValidationError, pydantic.ValidationError):
        return "rejected"
    return "accepted"
