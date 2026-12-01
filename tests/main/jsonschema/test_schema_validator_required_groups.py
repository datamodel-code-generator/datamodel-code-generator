"""Check the group rules of if/then/else branches and of sites typed as a referenced class (#7700, #7701, #7702)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from datamodel_code_generator import DataModelType, Error, Formatter, InputFileType
from datamodel_code_generator.model.base import TEMPLATE_DIR
from tests.conftest import assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_generate_and_assert,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups.json"
READ_ONLY_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_read_only.json"
SITES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_sites.json"
SITES_DRAFT_7_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_sites_draft7.json"
ISSUE_7702_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_issue_7702.json"
MAPPED_SITE_PATH = JSON_SCHEMA_DATA_PATH / "mapped_ref_schema_validators/order_site_rules.json"
DOCUMENTS = (
    {"partition": {"partitioning": True, "schemes": [1]}},
    {"partition": {"partitioning": False, "schemes": [1]}},
    {"partition": {"partitioning": True}},
    {"partition": {"schemes": [1]}},
    {"rounds": {"alternating": True}},
    {"rounds": {"alternating": False, "rounds": 1}},
    {"rounds": {"alternating": True, "schemes": [1]}},
    {"rounds": {"rounds": 1}},
    {"direct": {"mode": "a", "x": 1}},
    {"direct": {"mode": "a", "y": 1}},
    {"direct": {"mode": "b", "y": 1}},
    {"direct": {"mode": "b", "x": 1}},
    {"direct": {"y": 1}},
    {"choice": {"kind": "one", "a": 1}},
    {"choice": {"kind": "one", "a": 1, "b": 1}},
    {"choice": {"kind": "one"}},
    {"choice": {"kind": "two", "c": 1}},
    {"choice": {"kind": "two", "a": 1}},
    {"choice": {"a": 1}},
    {"composed": {"on": True, "a": 1, "c": 1, "d": 1}},
    {"composed": {"on": True, "a": 1, "c": 1, "e": 1}},
    {"composed": {"on": True, "a": 1, "c": 1}},
    {"composed": {"on": True, "a": 1, "d": 1}},
    {"composed": {"on": True, "c": 1, "d": 1}},
    {"composed": {"on": True, "a": 1, "b": 1, "c": 1, "d": 1}},
    {"composed": {"on": False, "b": 1}},
    {"forbidden": {"lock": False, "r": 1}},
    {"forbidden": {"p": 1}},
    {"forbidden": {"q": 1}},
    {"forbidden": {"lock": True, "s": 1}},
    {"forbidden": {"lock": True, "r": 1}},
    {"forbidden": {"lock": True}},
    {"unsupported": {"k": True, "a": 1}},
    {"unsupported": {"k": True, "b": 2}},
    {"unsupported": {"k": True, "a": 2, "b": 1}},
    {"unsupported": {"k": True, "a": 2}},
    {"bare": {"a": 1, "b": 1}},
    {"bare": {"a": 1}},
    {"bare": {"b": 1}},
    {"child": {"partitioning": True, "schemes": [1], "label": "l"}},
    {"child": {"partitioning": True, "label": "l"}},
    {"names": {"wire-kind": "a", "wireValue": 1}},
    {"names": {"wire-kind": "a"}},
    {"names": {"wire-kind": "b"}},
    {"names": {"wire-kind": "b", "other-value": 1}},
    {"names": {"wireValue": 1}},
    {"trueFirst": {"kind": True}},
    {"trueFirst": {"kind": 1}},
    {"trueFirst": {"kind": 1.0, "note": "n"}},
    {"trueFirst": {"kind": 2}},
    {"oneFirst": {"kind": True}},
    {"oneFirst": {"kind": 1}},
    {"oneFirst": {"kind": True, "note": "n"}},
    {"coerced": {"x": 2, "a": 1}},
    {"coerced": {"x": "2", "a": 1}},
    {"coerced": {"x": "2", "b": 1}},
    {"coerced": {"x": 3, "b": 1}},
)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--snake-case-field",),
        ("--allow-population-by-field-name",),
        ("--strict-types", "str", "bytes", "int", "float", "bool", "--use-title-as-name"),
    ],
    ids=["default", "snake_case_field", "population_by_field_name", "strict_types"],
)
def test_schema_validator_required_groups(output_file: Path, option: tuple[str, ...]) -> None:
    """Accept and reject objects as the group rules of the branch the condition selects do, as the schema does.

    A branch checks its ``not``, ``anyOf`` and ``oneOf`` of required-only members, a ``not`` of an ``anyOf`` of them,
    and the ``required`` and groups of its allOf members and of the schema its ``$ref`` names. A branch keyword that
    is not a presence rule stays unchecked (``unsupported``: the model accepts what the schema rejects there, never the
    reverse). A condition on ``true`` and one on ``1`` are two rules. A condition reads the value a patternProperties
    rule coerces (``coerced``: the lax model reads ``"2"`` as the integer 2 the schema rejects it for).
    """
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            *option,
        ],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Groups") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


@pytest.mark.parametrize("template", ["builtin_jinja", "custom_directory", "custom_helper"])
def test_schema_validator_required_groups_templates(output_file: Path, tmp_path: Path, template: str) -> None:
    """Check the branch group rules through the built-in templates, an empty template folder and a custom helper."""
    custom_dirs = {
        "builtin_jinja": TEMPLATE_DIR,
        "custom_directory": tmp_path,
        "custom_helper": DATA_PATH / "templates/schema_validators_presence",
    }
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            "--custom-template-dir",
            str(custom_dirs[template]),
        ],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Groups") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


CUSTOM_HELPER_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_custom_helper.json"
CASE_INSENSITIVE_HELPER = """class {{ schema_runtime_validation_base_class_name }}(BaseModel):
{%- if has_conditional_required %}
    __json_schema_conditional_required__: ClassVar[tuple[Any, ...]] = ()

    @model_validator(mode='before')
    @classmethod
    def _validate_json_schema_runtime_rules(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for rule in cls.__json_schema_conditional_required__:
            matches = all(
                any(name in data and cls._json_schema_conditional_any(data[name], expected) for name in names)
                for names, expected in rule['condition']
            )
            for group in rule['then_required_groups'] if matches else rule['else_required_groups']:
                if not all(any(name in data for name in names) for names in group):
                    raise ValueError('Conditional required properties are missing')
        return data
{%- endif %}
{%- if has_json_value %}

    @classmethod
    def _json_schema_json_value(cls, value: Any) -> Any:
        return value
{%- endif %}
{%- if has_conditional_json_equality %}

    @classmethod
    def _json_schema_conditional_any(cls, value: Any, expected: Any) -> bool:
        return any(str(value).lower() == str(item).lower() for item in expected)
{%- endif %}


HELPER_VERSION = 1
"""


def test_schema_validator_required_groups_custom_helper(output_file: Path, tmp_path: Path) -> None:
    """A helper override written for 0.106.0 keeps writing the if/then required check and the value comparison.

    The override compares condition values without case and ends with a module-level statement: the branch's ``anyOf``
    is checked by the generated group evaluator, which the class opens with, and reads the condition with the
    override's comparison, so ``"X"`` selects ``then`` for both rules (the schema says ``else``).
    """
    custom_dir = tmp_path / "templates"
    (custom_dir / "pydantic_v2").mkdir(parents=True)
    (custom_dir / "pydantic_v2/schema_runtime_validation_helpers.jinja2").write_text(
        CASE_INSENSITIVE_HELPER, encoding="utf-8"
    )
    run_main_and_assert(
        input_path=CUSTOM_HELPER_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            *("--generate-schema-validators", "--custom-template-dir", str(custom_dir)),
        ],
    )
    with _generated_model(output_file, CUSTOM_HELPER_PATH.stem, "Pick") as model:
        assert_output(
            _verdicts(
                CUSTOM_HELPER_PATH,
                model,
                (
                    {"kind": "x", "a": 1, "c": 1},
                    {"kind": "x", "a": 1},
                    {"kind": "X", "a": 1, "d": 1},
                    {"kind": "X", "b": 1},
                    {"kind": "y", "b": 1},
                ),
            ),
            name="payloads",
        )


HELPER_HEADER = "class {{ schema_runtime_validation_base_class_name }}(BaseModel):\n"
HELPER_HEADER_SHAPES = {
    "multiline_bases": (HELPER_HEADER, "class {{ schema_runtime_validation_base_class_name }}(\n    BaseModel,\n):\n"),
    "comment_after_colon": (HELPER_HEADER, HELPER_HEADER.replace("\n", "  # Runtime validators\n")),
    "decorator": (
        HELPER_HEADER,
        "def _keep(cls):\n    return cls\n\n\n@_keep\n" + HELPER_HEADER,
    ),
    "docstring": (HELPER_HEADER, HELPER_HEADER + '    """Runtime validators."""\n\n'),
    "comment_between": (HELPER_HEADER, HELPER_HEADER + "\n    # Runtime validators\n\n"),
    "docstring_and_comment": (HELPER_HEADER, HELPER_HEADER + '    """Runtime validators."""\n    # Members\n'),
}


@pytest.mark.parametrize("shape", HELPER_HEADER_SHAPES)
def test_schema_validator_required_groups_custom_helper_header_shapes(
    shape: str, output_file: Path, tmp_path: Path
) -> None:
    """A helper override takes the generated group checks whatever its class statement looks like.

    The override compares condition values without case and ends with a module-level statement: the branch's ``anyOf``
    is checked by the generated group evaluator, which the class opens with, and reads the condition with the
    override's comparison, so ``"X"`` selects ``then`` for both rules (the schema says ``else``); every shape of the
    class header has the verdicts of the one-line header.
    """
    old, new = HELPER_HEADER_SHAPES[shape]
    custom_dir = tmp_path / "templates"
    (custom_dir / "pydantic_v2").mkdir(parents=True)
    (custom_dir / "pydantic_v2/schema_runtime_validation_helpers.jinja2").write_text(
        CASE_INSENSITIVE_HELPER.replace(old, new, 1), encoding="utf-8"
    )
    run_main_and_assert(
        input_path=CUSTOM_HELPER_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            *("--generate-schema-validators", "--custom-template-dir", str(custom_dir)),
        ],
    )
    with _generated_model(output_file, CUSTOM_HELPER_PATH.stem, "Pick") as model:
        assert_output(
            _verdicts(
                CUSTOM_HELPER_PATH,
                model,
                (
                    {"kind": "x", "a": 1, "c": 1},
                    {"kind": "x", "a": 1},
                    {"kind": "X", "a": 1, "d": 1},
                    {"kind": "X", "b": 1},
                    {"kind": "y", "b": 1},
                ),
            ),
            name="payloads",
        )


def test_schema_validator_required_groups_custom_helper_body_on_header_line(output_file: Path, tmp_path: Path) -> None:
    """A helper override whose class body is on the line of its header takes the generated group checks."""
    custom_dir = tmp_path / "templates"
    (custom_dir / "pydantic_v2").mkdir(parents=True)
    (custom_dir / "pydantic_v2/schema_runtime_validation_helpers.jinja2").write_text(
        "class {{ schema_runtime_validation_base_class_name }}(BaseModel): pass\n", encoding="utf-8"
    )
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            *("--generate-schema-validators", "--custom-template-dir", str(custom_dir)),
        ],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Groups") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


JSON_VALUES_HELPER_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_custom_helper_json_values.json"


def test_schema_validator_required_groups_custom_helper_json_values(output_file: Path, tmp_path: Path) -> None:
    """A helper override compares condition values that are a list or an object holding a boolean.

    The condition ``enum`` is ``[["a"], {"k": true}]``: the override's comparison, written for the list and the
    object that hold a value Python conflates with a number, selects ``then`` for ``{"K": true}`` and ``else`` for
    ``{"k": 1}``.
    """
    custom_dir = tmp_path / "templates"
    (custom_dir / "pydantic_v2").mkdir(parents=True)
    (custom_dir / "pydantic_v2/schema_runtime_validation_helpers.jinja2").write_text(
        CASE_INSENSITIVE_HELPER, encoding="utf-8"
    )
    run_main_and_assert(
        input_path=JSON_VALUES_HELPER_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            *("--generate-schema-validators", "--custom-template-dir", str(custom_dir)),
        ],
    )
    with _generated_model(output_file, JSON_VALUES_HELPER_PATH.stem, "Pick") as model:
        assert_output(
            _verdicts(
                JSON_VALUES_HELPER_PATH,
                model,
                (
                    {"kind": ["a"], "a": 1},
                    {"kind": ["a"], "b": 1},
                    {"kind": {"K": True}, "a": 1},
                    {"kind": {"K": True}, "b": 1},
                    {"kind": {"k": 1}, "b": 1},
                    {"kind": {"k": 1}, "a": 1},
                ),
            ),
            name="payloads",
        )


@pytest.mark.parametrize(
    "template",
    [
        (
            "{% if has_required_groups %}class {{ schema_runtime_validation_base_class_name }}(BaseModel):\n"
            "    pass\n{% endif %}"
        ),
        "class {{ schema_runtime_validation_base_class_name }}(BaseModel:\n    pass\n",
    ],
    ids=["no_class", "not_python"],
)
def test_schema_validator_required_groups_custom_helper_without_class(
    template: str, output_file: Path, tmp_path: Path
) -> None:
    """A helper override that writes no class for the generated group checks to go into is refused."""
    custom_dir = tmp_path / "templates"
    (custom_dir / "pydantic_v2").mkdir(parents=True)
    (custom_dir / "pydantic_v2/schema_runtime_validation_helpers.jinja2").write_text(template, encoding="utf-8")
    run_generate_and_assert(
        input_=INPUT_PATH,
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        expected_error=Error,
        output_model_type=DataModelType.PydanticV2BaseModel,
        generate_schema_validators=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        custom_template_dir=custom_dir,
    )


def test_schema_validator_required_groups_modules(output_dir: Path) -> None:
    """A child whose own rules are branch group rules keeps the if/then required rule of a base in another module.

    ``child.py`` renders its own core helper for ``Other``'s if/then rule; ``Child`` takes the parent's rule rows, so
    ``{"kind": "metric"}`` is rejected for the missing ``metric`` as ``Parent`` rejects it.
    """
    input_path = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_modules"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            "--generate-schema-validators",
        ],
    )
    with _generated_package_module(output_dir, "child") as module:
        assert_output(
            "".join(
                f"{json.dumps(document)}: {_accepts(module.Child.model_validate, document)}\n"
                for document in (
                    {"kind": "metric"},
                    {"kind": "metric", "metric": "m"},
                    {"mode": "x"},
                    {"mode": "x", "a": "a"},
                    {"other": {"k": "v"}},
                )
            ),
            name="payloads",
        )


def test_schema_validator_required_groups_read_only(output_file: Path) -> None:
    """A request model keeps the branch and site group rules of its properties and drops those of a read-only one."""
    run_main_and_assert(
        input_path=READ_ONLY_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )
    with _generated_model(output_file, READ_ONLY_PATH.stem, "OrderResponse") as model:
        assert_output(
            _verdicts(
                READ_ONLY_PATH,
                model,
                (
                    {"kind": "a", "note": "n"},
                    {"kind": "a"},
                    {"kind": "a", "id": 1, "note": "n"},
                    {"id": 1, "tag": "t"},
                    {"id": 1},
                    {"kind": "b"},
                    {"range": {"start": 1}},
                    {"range": {"start": 1, "end": 2}},
                    {"frozen": {"start": 1}},
                ),
            ),
            name="payloads",
        )


SITE_DOCUMENTS = (
    {"direct": {"start": 1, "endValue": 2}},
    {"open": {"start": 1}},
    {"open": {"start": 1, "endValue": 2}},
    {"sibling": {"start": 1, "endValue": 2}},
    {"needs": {"start": 1}},
    {"needs": {"start": 1, "endValue": 2}},
    {"either": {"start": 1}},
    {"either": {"start": 1, "step": 1}},
    {"switch": {"start": 0}},
    {"switch": {"start": 0, "endValue": 1}},
    {"switch": {"start": 1}},
    {"switch": {"start": 1, "endValue": 1}},
    {"list": [{"start": 1}]},
    {"list": [{"start": 1}, {"start": 1, "endValue": 2}]},
    {"map": {"a": {"start": 1}}},
    {"map": {"a": {"start": 1, "endValue": 2}}},
    {"nested": {"inner": {"start": 1, "endValue": 2}}},
    {"union": None},
    {"union": {"start": 1, "endValue": 2}},
    {"mixed": {"name": "n"}},
    {"mixed": {"start": 1, "endValue": 2}},
    {"kept": {"start": 1, "endValue": 2}},
    {"extended": {"start": 1}},
    {"extended": {"start": 1, "endValue": 2}},
    {"named": {"start": 1, "endValue": 2}},
    {"restated": {"start": 1}},
    {"probe": {"scheme": {"start": 1}}},
    {"probe": {"scheme": {"start": 1, "endValue": 2}}},
)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--snake-case-field",),
        ("--allow-population-by-field-name",),
        ("--strict-types", "str", "bytes", "int", "float", "bool", "--use-title-as-name"),
    ],
    ids=["default", "snake_case_field", "population_by_field_name", "strict_types"],
)
def test_schema_validator_required_groups_sites(output_file: Path, option: tuple[str, ...]) -> None:
    """Check the group rules of a site typed as the class it references, which the class leaves unchecked.

    An allOf of a ``$ref`` and other members, or a ``$ref`` beside keywords, keeps the referenced class as its type;
    its holder checks the ``required``, groups and if/then/else of the other parts at the site's path: a property, an
    item, a map value, a union branch. A direct ``$ref`` to the class still accepts what those parts forbid. A site
    kept as a class of its own checks them itself and adds no row to its holder. A union branch without the rule
    leaves the site unchecked (``mixed``: the model accepts what the schema rejects there, never the reverse); so does
    --allow-population-by-field-name where the referenced class is not built yet when its holder is.
    """
    run_main_and_assert(
        input_path=SITES_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
            *option,
        ],
    )
    with _generated_model(output_file, SITES_PATH.stem, "Sites") as model:
        assert_output(_verdicts(SITES_PATH, model, SITE_DOCUMENTS), name="payloads")


def test_schema_validator_required_groups_sites_draft_7(output_file: Path) -> None:
    """Leave the keywords beside a draft-07 ``$ref`` unchecked, as that draft ignores them; an allOf site checks."""
    run_main_and_assert(
        input_path=SITES_DRAFT_7_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--generate-schema-validators",
        ],
    )
    with _generated_model(output_file, SITES_DRAFT_7_PATH.stem, "Draft7Sites") as model:
        assert_output(
            _verdicts(
                SITES_DRAFT_7_PATH,
                model,
                (
                    {"sibling": {"start": 1, "end": 2}},
                    {"open": {"start": 1}},
                    {"open": {"start": 1, "end": 2}},
                ),
            ),
            name="payloads",
        )


def test_schema_validator_required_groups_issue_7702(output_file: Path) -> None:
    """Reject ``end`` at ``Probe.scheme`` only, with the command of #7702; the field stays typed ``Ladder``.

    The command without its MISSING sentinel options, whose import depends on the Pydantic version.

    A ``Ladder`` instance passed in Python is not checked (it is no mapping), so ``Probe(scheme=Ladder(start=1))``
    constructs as before.
    """
    run_main_and_assert(
        input_path=ISSUE_7702_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--strict-types",
            "str",
            "bytes",
            "int",
            "float",
            "bool",
            "--use-title-as-name",
            "--generate-schema-validators",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    with _generated_model(output_file, ISSUE_7702_PATH.stem, "Probe") as model:
        ladder = model.model_fields["scheme"].annotation
        assert_output(
            _verdicts(ISSUE_7702_PATH, model, ({"scheme": {"start": 1}}, {"scheme": {"start": 1, "end": 5}}))
            + f"Probe(scheme=Ladder(start=1)): {_accepts(model, scheme=ladder(start=1))}\n"
            + f"Probe(scheme=Ladder(start=1, end=5)): {_accepts(model, scheme=ladder(start=1, end=5))}\n"
            + f"Ladder(start=1, end=5): {_accepts(ladder.model_validate, {'start': 1, 'end': 5})}\n",
            name="payloads",
        )


@pytest.mark.parametrize(
    "option", [(), ("--allow-population-by-field-name",)], ids=["default", "population_by_field_name"]
)
def test_schema_validator_required_groups_mapped_site(output_file: Path, option: tuple[str, ...]) -> None:
    """Check a site whose ``$ref`` --external-ref-mapping maps by JSON names; none where field names may key it."""
    run_main_and_assert(
        input_path=MAPPED_SITE_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--strict-refs",
            "--external-ref-mapping",
            f"{MAPPED_SITE_PATH.parent / 'absent_shared.json'}=mycompany.shared",
            "--generate-schema-validators",
            *option,
        ],
    )


def _verdicts(input_path: Path, model: type[pydantic.BaseModel], documents: tuple[object, ...]) -> str:
    """Return the schema's verdict and the model's in Python and in JSON for each document, one per line."""
    schema = json.loads(input_path.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    return "".join(
        f"{json.dumps(document)} ({'valid' if validator.is_valid(document) else 'invalid'}): "
        f"{_accepts(model.model_validate, document)}/{_accepts(model.model_validate_json, json.dumps(document))}\n"
        for document in documents
    )


def _accepts(validate: Callable[..., object], *args: object, **kwargs: object) -> str:
    """Return whether ``validate`` accepts its arguments."""
    try:
        validate(*args, **kwargs)
    except pydantic.ValidationError:
        return "rejected"
    return "accepted"
