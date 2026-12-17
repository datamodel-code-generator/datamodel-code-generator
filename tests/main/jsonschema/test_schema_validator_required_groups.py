"""Check the group rules of if/then/else branches and of sites no model is built of (#7700, #7701, #7702, #7923)."""

from __future__ import annotations

import contextlib
import json
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from datamodel_code_generator.model.base import TEMPLATE_DIR
from tests.conftest import assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path


INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups.json"
READ_ONLY_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_read_only.json"
SITES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_sites.json"
SITES_DRAFT_7_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_sites_draft7.json"
ISSUE_7702_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_issue_7702.json"
ISSUE_7923_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_issue_7923.json"
ROOT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_root.json"
ROOT_REF_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_root_ref.json"
ROOT_UNION_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_required_groups_root_union.json"
BOOLEAN_NUMBER_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_conditional_boolean_number.json"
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


@pytest.mark.parametrize("template", ["builtin_jinja", "custom_directory"])
def test_schema_validator_required_groups_templates(output_file: Path, tmp_path: Path, template: str) -> None:
    """Check the branch group rules through the built-in templates and an empty template folder."""
    custom_dirs = {
        "builtin_jinja": TEMPLATE_DIR,
        "custom_directory": tmp_path,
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
"""


def test_schema_validator_required_groups_custom_helper(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """A helper override gets what 0.106.0 wrote, and a warning that the group checks of this release are left out.

    The override compares condition values without case, so ``"X"`` selects ``then`` for both rules (the schema says
    ``else``); the ``anyOf`` of ``then``, the ``not`` of an ``anyOf`` and the ``required`` beside the ``$ref`` of ``e``
    are not checked, with one warning for the three, and the condition lists a list and an object, which the
    override's comparison gets as 0.106.0 gave it.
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
                    {"kind": "y", "b": 1, "c": 1},
                    {"kind": "y", "b": 1, "e": {}},
                ),
            ),
            name="payloads",
        )
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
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
    with _generated_model(output_file, READ_ONLY_PATH.stem, "OrderRequest") as model:
        assert_output(
            _verdicts(
                READ_ONLY_PATH,
                model,
                (
                    {"kind": "a", "note": "n"},
                    {"kind": "a"},
                    {"range": {"start": 1}},
                    {"range": {"start": 1, "end": 2}},
                    {"frozen": {"start": 1}},
                ),
            ),
            name="request_payloads",
        )


def test_schema_validator_conditional_boolean_and_number_conditions(output_file: Path) -> None:
    """Two if/then/else whose conditions differ only as ``true`` and ``1`` write a rule each.

    0.106.0 merged them into one rule, since ``True == 1`` in Python, and accepted ``{"kind": 1}``.
    """
    run_main_and_assert(
        input_path=BOOLEAN_NUMBER_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            "--generate-schema-validators",
        ],
    )
    with _generated_model(output_file, BOOLEAN_NUMBER_PATH.stem, "Switch") as model:
        assert_output(
            _verdicts(
                BOOLEAN_NUMBER_PATH,
                model,
                ({"kind": 1}, {"kind": 1, "a": "x"}, {"kind": True}, {"kind": True, "a": "x"}, {"kind": 2}),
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
    {"source": {"url": "u"}},
    {"source": {"url": "u", "filePath": "p"}},
    {"source": {}},
    {"extensions": {"x-a": {"url": "u"}}},
    {"extensions": {"x-a": {"url": "u", "filePath": "p"}}},
    {"extensions": {"x-a": {}}},
    {"sourceTable": {"name": "n", "s": {"filePath": "p"}}},
    {"sourceTable": {"name": "n", "s": {}}},
    {"sourceMap": {"s": {"filePath": "p"}}},
    {"sourceMap": {"s": {"url": "u", "filePath": "p"}}},
    {"sourceMaps": {"m": {"s": {"url": "u"}}}},
    {"sourceMaps": {"m": {"s": {}}}},
    {"sources": [{"url": "u"}]},
    {"sources": [{"url": "u"}, {}]},
    {"anySource": {"url": "u", "filePath": "p"}},
    {"anySource": {}},
    {"notBoth": {"url": "u"}},
    {"notBoth": {"url": "u", "filePath": "p"}},
    {"notAny": {}},
    {"notAny": {"filePath": "p"}},
    {"needsUrl": {"url": "u"}},
    {"needsUrl": {}},
    {"untyped": {"filePath": "p"}},
    {"untyped": {"url": "u", "filePath": "p"}},
    {"untyped": "s"},
    {"conditional": {"url": "u", "filePath": "p"}},
    {"conditional": {}},
    {"conditional": {"url": "u"}},
    {"sourceOrText": "s"},
    {"sourceOrText": {"url": "u"}},
    {"sourceOrText": {}},
    {"sourceOrModel": {"label": "l"}},
    {"sourceOrModel": {"url": "u", "filePath": "p"}},
    {"keywords": {"a-b": 1}},
    {"keywords": {"a-b": 1, "class": 1}},
    {"keywords": {}},
    {"namedSource": {"url": "u"}},
    {"namedSource": {}},
    {"namedSources": [{"filePath": "p"}]},
    {"namedSources": [{"url": "u", "filePath": "p"}]},
    {"modelSource": {"url": "u", "filePath": "p"}},
    {"composedSource": {"url": "u", "filePath": "p"}},
    {"refSource": {"url": "u", "filePath": "p"}},
    {"theme": {"lightMode": "l"}},
    {"theme": {}},
    {"plain": {}},
    {"pet": {"petType": "c", "meowVolume": 1}},
    {"pet": {"meowVolume": 1}},
    {"pet": {"pet_type": "c", "meow_volume": 1}},
    {"inlinePet": {"petType": "d", "barkVolume": 1}},
    {"inlinePet": {"barkVolume": 1}},
    {"inlinePet": {"pet_type": "d", "bark_volume": 1}},
    {"inline_pet": {"pet_type": "d", "bark_volume": 1}},
    {"branchTheme": {"lightMode": "l"}},
    {"branchTheme": {}},
    {"branchTheme": {"light_mode": "l"}},
    {"allOfTheme": {"lightMode": "l"}},
    {"allOfTheme": {}},
    {"allOfTheme": {"light_mode": "l"}},
    {"nestedTheme": {"lightMode": "l"}},
    {"nestedTheme": {}},
    {"nestedTheme": {"light_mode": "l"}},
    {"allOfRefPet": {"petType": "c", "meowVolume": 1}},
    {"allOfRefPet": {"meowVolume": 1}},
    {"allOfRefPet": {"pet_type": "c", "meow_volume": 1}},
)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--snake-case-field",),
        ("--allow-population-by-field-name",),
        ("--snake-case-field", "--allow-population-by-field-name"),
        ("--strict-types", "str", "bytes", "int", "float", "bool", "--use-title-as-name"),
    ],
    ids=["default", "snake_case_field", "population_by_field_name", "field_names", "strict_types"],
)
def test_schema_validator_required_groups_sites(output_file: Path, option: tuple[str, ...]) -> None:
    """Check the group rules of a site typed as the class it references, which the class leaves unchecked.

    An allOf of a ``$ref`` and other members, or a ``$ref`` beside keywords, keeps the referenced class as its type;
    its holder checks the ``required``, groups and if/then/else of the other parts at the site's path: a property, an
    item, a map value, a union branch. A direct ``$ref`` to the class still accepts what those parts forbid. A site
    kept as a class of its own checks them itself and adds no row to its holder. A union branch without the rule
    leaves the site unchecked (``mixed``: the model accepts what the schema rejects there, never the reverse); so does
    --allow-population-by-field-name where the referenced class is not built yet when its holder is.

    An object that lists no properties (a property, a pattern or additional property value, an item, a union branch,
    a ``$defs`` entry written as a ``RootModel`` of a mapping) is a mapping keyed by the input names: its holder, or
    its root model, checks its ``required``, groups and if/then/else by those names (#7923). An untyped site leaves a
    value that is not an object unchecked; a union with an object model branch (``sourceOrModel``) leaves it unchecked.
    A site typed as a union of models (``pet``, ``inlinePet``: oneOf of ``$ref`` classes; ``branchTheme``: properties
    in a branch; ``allOfTheme``, ``nestedTheme``, ``allOfRefPet``: a branch composed by an allOf or a union) takes
    its field names under --allow-population-by-field-name, as a ``$ref`` site does: it is checked by JSON names
    without that option, and left unchecked with it, which warns of the site (``field_names``).
    """
    with _site_warnings(option):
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
    ("input_path", "documents"),
    [
        (ISSUE_7923_PATH, ({"x-a": {"a": 1}}, {"x-a": {"a": 1, "b": 2}}, {"x-a": {}}, {"x-a": {"b": 2}})),
        (
            ROOT_PATH,
            (
                {"name": "n", "url": "u"},
                {"name": "n", "url": "u", "filePath": "p"},
                {"name": "n"},
                {"url": "u"},
            ),
        ),
        (ROOT_REF_PATH, ({"url": "u"}, {"url": "u", "filePath": "p"}, {})),
        (ROOT_UNION_PATH, ("s", {"url": "u"}, {"url": "u", "filePath": "p"}, {})),
    ],
    ids=["issue_7923", "root", "root_ref", "root_union"],
)
def test_schema_validator_required_groups_unbuilt_root(
    output_file: Path, input_path: Path, documents: tuple[object, ...]
) -> None:
    """Check the group rules of a root object that lists no properties, written as a mapping, on its own input.

    The root of #7923 holds its ``x-`` values, whose oneOf groups it checks at their path; a root whose own ``required``
    and oneOf groups sit beside no properties, or beside a ``$ref`` to an open object, is a ``RootModel`` of a
    mapping that checks them on its input, as does one whose union has such an object branch (``root_union``: a
    string stays valid).
    """
    run_main_and_assert(
        input_path=input_path,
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
    with _generated_model(output_file, input_path.stem, "Config") as model:
        assert_output(_verdicts(input_path, model, documents), name="payloads")


@pytest.mark.parametrize(
    "option", [(), ("--allow-population-by-field-name",)], ids=["default", "population_by_field_name"]
)
def test_schema_validator_required_groups_mapped_site(output_file: Path, option: tuple[str, ...]) -> None:
    """Check a site whose ``$ref`` --external-ref-mapping maps by JSON names; none where field names may key it."""
    with _site_warnings(option):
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


@contextlib.contextmanager
def _site_warnings(option: tuple[str, ...]) -> Generator[None, None, None]:
    """Run as the suite does, which fails on a warning; with --allow-population-by-field-name, check the warnings.

    A site left unchecked for that option warns of itself, one warning for each.
    """
    if "--allow-population-by-field-name" not in option:
        yield
        return
    with pytest.warns(UserWarning, match="required-group checks of the site") as record:
        yield
    assert_output(
        "".join(f"{warning.message}\n" for warning in record if issubclass(warning.category, UserWarning)),
        name="warnings",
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
