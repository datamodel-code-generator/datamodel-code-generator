"""End-to-end coverage for the root models of object maps under ``--use-root-model-type-alias``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import msgspec
import pytest
from pydantic import RootModel, TypeAdapter, ValidationError

from tests.capabilities import holds
from tests.conftest import assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES = "--keep-constrained-map-roots-as-classes"
KEEP_ROOT_MODEL_BASES_OF_FIELDLESS_CHILDREN = "--keep-root-model-bases-of-fieldless-children"
USE_ROOT_MODEL_TYPE_ALIAS = "--use-root-model-type-alias"
MAP_ROOTS_PATH = JSON_SCHEMA_DATA_PATH / "root_model_type_alias_map_roots"
OPEN_API_INPUTS = {
    "openapi": "root_model_type_alias_map_roots.yaml",
    "nullable_object_maps": "nullable_object_maps.yaml",
}
"""The OpenAPI documents of the cases, by input name; every other input is a JSON Schema of ``MAP_ROOTS_PATH``."""
REQUEST_RESPONSE = ("--read-only-write-only-model-type", "request-response")
SCHEMA_VALIDATORS = "--generate-schema-validators"
TWO_ITEMS = {"a": {"name": "n"}, "b": {"name": "m"}}
THREE_ITEMS = {**TWO_ITEMS, "c": {"name": "o"}}
TWO_LABELS = {"a": "x", "b": "y"}
FOUR_BRANCHES = {key: {} for key in "abcd"}
MAP_PAYLOADS: dict[str, dict[str, object]] = {
    "Labels": {"valid one key": {"a": "x"}, "invalid two keys": TWO_LABELS},
    "MinLabels": {"valid one key": {"a": "x"}, "invalid no key": {}},
    "ItemMap": {"valid two items": TWO_ITEMS, "invalid three items": THREE_ITEMS},
    "CountOnly": {"valid one key": {"a": 1}, "invalid two keys": {"a": 1, "b": 2}},
    "AnyValues": {"valid one key": {"a": [1]}, "invalid two keys": {"a": 1, "b": None}},
    "LookaroundValues": {"valid y value": {"a": "y"}, "invalid x value": {"a": "x"}},
    "RefLabels": {"valid one key": {"a": "x"}, "invalid two keys": TWO_LABELS},
    "PlainMap": {"valid two keys": TWO_LABELS},
    "KeyPatternCount": {"valid two keys": TWO_LABELS, "invalid three keys": {**TWO_LABELS, "c": "z"}},
    "PatternKeys": {
        "valid two keys": {"x1": "a", "x2": "b"},
        "invalid three keys": {"x1": "a", "x2": "b", "x3": "c"},
        "invalid other key": {"y": "a"},
    },
    "NullableMap": {"valid null": None, "invalid two keys": TWO_LABELS},
}
PAYLOADS: dict[str, dict[str, dict[str, object]]] = {
    "maps": MAP_PAYLOADS,
    "cycle": {
        "Tree": {
            "valid two levels": {"a": {"tree": {"b": {}}}},
            "invalid four branches": FOUR_BRANCHES,
        },
        "Forest": {
            "valid nested tree": {"branch": {"tree": {"a": {}}}},
            "invalid nested tree": {"branch": {"tree": FOUR_BRANCHES}},
        },
    },
    "root": {"Settings": {"valid two keys": {"a": 1, "b": 2}, "invalid three keys": {"a": 1, "b": 2, "c": 3}}},
    "other_document": {
        "Labels": MAP_PAYLOADS["Labels"],
        "MinLabels": MAP_PAYLOADS["MinLabels"],
    },
    "request_response": {
        "ItemMapRequest": {"valid two items": TWO_ITEMS, "invalid three items": THREE_ITEMS},
        "ItemMapResponse": {"valid two items": TWO_ITEMS, "invalid three items": THREE_ITEMS},
        "PatternItemsRequest": {
            "valid two items": {"x1": {"name": "n"}, "x2": {"name": "m"}},
            "invalid three items": {"x1": {"name": "n"}, "x2": {"name": "m"}, "x3": {"name": "o"}},
        },
    },
    "openapi": {"Labels": MAP_PAYLOADS["Labels"]},
    "wrapper": {
        "Labels": MAP_PAYLOADS["Labels"],
        "Wrapper": {"valid string property": {"name": "n"}, "invalid int property": {"name": 1}},
    },
    "nullable_object_maps": {
        "ValueRoot": {"valid one key": {"a": 1}, "valid null": None, "invalid no key": {}},
    },
}
"""The payloads each model of an input parses, by model name: the label says whether the schema accepts it."""


def _case(input_name: str, case_id: str, *extra_args: str, changes: bool = True, payloads: bool = True) -> object:
    """Return a case of ``test_constrained_map_roots_as_classes``."""
    return pytest.param(input_name, list(extra_args), changes, payloads, id=f"{input_name}-{case_id}")


def _type_name(value: object) -> str:
    """Return the name of a value's class, ``alias`` for a bare ``RootModel[...]``, whose name varies by Python."""
    value_type = type(value)
    if getattr(value_type, "__pydantic_generic_metadata__", {}).get("origin") is RootModel:
        return "alias"
    return value_type.__name__


def _outcome(model: type[object], payload: object) -> str:
    """Return the value a payload parses to and its type, or the types of the errors Pydantic reports for it."""
    adapter = TypeAdapter(model)
    try:
        parsed = adapter.validate_python(payload)
    except ValidationError as error:
        return "rejected: " + ", ".join(sorted({item["type"] for item in error.errors()}))
    return f"accepted {adapter.dump_python(parsed)!r} as {_type_name(parsed)}"


def _outcomes(output_path: Path, input_name: str, name: str) -> str:
    """Return the outcomes of the payloads of every model of an input, and the field types of ``Model()``."""
    outcomes = f"{name}\n"
    for model_name, cases in PAYLOADS[input_name].items():
        with _generated_model(output_path, f"map_roots_{name}", model_name) as model:
            outcomes += "".join(
                f"{model_name} {label}: {_outcome(model, payload)}\n" for label, payload in cases.items()
            )
    if input_name == "maps":
        with _generated_model(output_path, f"map_roots_{name}", "Model") as model:
            empty = model()
            outcomes += f"Model() field types: {[_type_name(getattr(empty, field)) for field in model.model_fields]}\n"
    return outcomes


@pytest.mark.cli_doc(
    options=[KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES],
    option_description="""Keep the root model of a constrained object map a class under `--use-root-model-type-alias`.

`--use-root-model-type-alias` writes a root model as an alias, `Tags = RootModel[list[str]]`, and keeps a class where
the alias cannot write what the root holds: field constraints, a pattern that needs the `python-re` regex engine, or the
rules of `--generate-schema-validators`. The root model of an object map, an object without properties whose
`additionalProperties` is a schema or that sets only `minProperties`, `maxProperties` or `propertyNames`, stays an
alias anyway, as in 0.104.0, so `Labels = RootModel[dict[str, str]]` drops `maxProperties: 1` and accepts any number
of keys, while an `allOf` of the same map is a class that keeps it. With this option such a map root is a class as
every other constrained root is: `class Labels(RootModel[dict[str, str]])` with `root: dict[str, str] = Field(...,
max_length=1)`. A map whose root holds no such constraint stays an alias. Pydantic v2 only.""",
    input_schema="jsonschema/root_model_type_alias_map_roots/maps.json",
    cli_args=[USE_ROOT_MODEL_TYPE_ALIAS, KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES],
    golden_output="main/jsonschema/root_model_type_alias_map_roots/constrained_map_roots_as_classes[maps-alias].option.py",
    comparison_output=(
        "main/jsonschema/root_model_type_alias_map_roots/constrained_map_roots_as_classes[maps-alias].default.py"
    ),
    related_options=[USE_ROOT_MODEL_TYPE_ALIAS, SCHEMA_VALIDATORS],
)
@pytest.mark.parametrize(
    ("input_name", "extra_args", "changes", "payloads"),
    [
        _case("maps", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("maps", "schema-validators", USE_ROOT_MODEL_TYPE_ALIAS, SCHEMA_VALIDATORS),
        _case("maps", "collapse", USE_ROOT_MODEL_TYPE_ALIAS, "--collapse-root-models"),
        _case("maps", "field-constraints", USE_ROOT_MODEL_TYPE_ALIAS, "--field-constraints"),
        _case(
            "maps",
            "validate-default",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--use-validate-default-for-root-model-type-aliases",
        ),
        _case("maps", "preset", USE_ROOT_MODEL_TYPE_ALIAS, "--preset", "standard-py312-20261127"),
        _case(
            "maps",
            "custom-template",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--custom-template-dir",
            str(DATA_PATH / "templates/root_alias_constraints"),
            changes=False,
            payloads=False,
        ),
        _case("maps", "type-alias", "--use-type-alias", changes=False),
        _case("maps", "class", changes=False),
        _case("maps", "class-schema-validators", SCHEMA_VALIDATORS, changes=False),
        _case(
            "maps",
            "dataclass",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--output-model-type",
            "dataclasses.dataclass",
            changes=False,
            payloads=False,
        ),
        _case(
            "maps",
            "typed-dict",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--output-model-type",
            "typing.TypedDict",
            changes=False,
            payloads=False,
        ),
        _case(
            "maps",
            "msgspec",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--output-model-type",
            "msgspec.Struct",
            changes=False,
            payloads=False,
        ),
        _case(
            "maps",
            "pydantic-dataclass",
            USE_ROOT_MODEL_TYPE_ALIAS,
            "--output-model-type",
            "pydantic_v2.dataclass",
            changes=False,
            payloads=False,
        ),
        _case("root", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("cycle", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("other_document", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("request_response", "alias", USE_ROOT_MODEL_TYPE_ALIAS, *REQUEST_RESPONSE),
        _case("request_response", "schema-validators", USE_ROOT_MODEL_TYPE_ALIAS, *REQUEST_RESPONSE, SCHEMA_VALIDATORS),
        _case("openapi", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("wrapper", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _case("nullable_object_maps", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
    ],
)
def test_constrained_map_roots_as_classes(
    tmp_path: Path, input_name: str, extra_args: list[str], *, changes: bool, payloads: bool
) -> None:
    """Keep constrained object map roots classes under ``--use-root-model-type-alias``, opt-in (#7619).

    Each case generates without ``--keep-constrained-map-roots-as-classes`` (``default``) and with it (``option``);
    a case the option does not change compares the two runs under one name. By default every map root is an alias that
    drops its ``minProperties``/``maxProperties`` (``Labels``, ``MinLabels``, ``ItemMap``, ``CountOnly``,
    ``AnyValues``, the document root ``Settings``, a map another document references, both request and response
    maps, an OpenAPI map, ``Tree`` whose values name it again), the pattern of its values that needs ``python-re``
    (``LookaroundValues``) and, under ``--generate-schema-validators``, the patternProperties rules and the count
    (``PatternKeys``, ``PatternKeysBeside``, ``PatternItemsRequest``), as in 0.104.0, so the invalid payloads are
    accepted. With the option each is a class, as without ``--use-root-model-type-alias``, and rejects them; the
    valid payloads parse to the same values, and ``Model().labels`` becomes a ``Labels`` unless
    ``--use-validate-default-for-root-model-type-aliases`` already validates it. A map whose root holds no such
    constraint (``PlainMap``, ``ShortValues``, ``KeyPattern``) stays an alias; ``RefLabels``, ``KeyPatternCount``
    and the maps of ``--use-single-dict-for-object-maps`` (the preset) were classes already, and a patternProperties
    or ``type: [object, null]`` map without that option counts nothing on its root, so stays an alias. A custom
    ``RootModelTypeAlias`` template, ``--use-type-alias``, root model classes and the other output model types are
    not changed. An object with a property and an ``allOf`` of such a map (``Wrapper``) keeps its default base beside
    the class, which Pydantic refuses as its base (#7626), and an OpenAPI ``nullable`` map (``ValueRoot``) is a class
    with the same root type, which rejects ``null`` as the alias does. The custom template keeps the lookaround
    pattern of ``LookaroundValues`` in a bare ``RootModel[...]``, which Pydantic refuses without ``python-re``, so
    that output does not build.
    """
    openapi_input = OPEN_API_INPUTS.get(input_name)
    input_path = OPEN_API_DATA_PATH / openapi_input if openapi_input else MAP_ROOTS_PATH / f"{input_name}.json"
    outcomes = ""
    for name, option_args in (("default", []), ("option", [KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES])):
        output_path = tmp_path / f"{name}.py"
        extra = [
            *("--output-model-type", "pydantic_v2.BaseModel"),
            *extra_args,
            *option_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ]
        input_file_type = "openapi" if openapi_input else "jsonschema"
        if changes:
            run_main_and_assert(
                input_path=input_path,
                output_path=output_path,
                input_file_type=input_file_type,
                extra_args=extra,
                name=name,
            )
        else:
            run_main_and_assert(
                input_path=input_path,
                output_path=output_path,
                input_file_type=input_file_type,
                extra_args=extra,
                name="model",
            )
        if payloads:
            outcomes += _outcomes(output_path, input_name, name)
    if payloads:
        assert_output(outcomes, name="outcomes")


ROOT_MODEL_CLASS_BASES_PATH = JSON_SCHEMA_DATA_PATH / "root_model_class_bases"
THREE_LABELS = {**TWO_LABELS, "c": "z"}
ROOT_MODEL_CLASS_BASES_PAYLOADS: dict[str, dict[str, object]] = {
    "wrapper": {"valid string property": {"wrapper": {"xa": "v"}}, "invalid int property": {"wrapper": {"xa": 1}}},
    "mixed": {"valid string property": {"mixed": {"n": "x"}}, "invalid int property": {"mixed": {"n": 1}}},
    "generic_base": {
        "valid map and list": {"k": {"a": "x"}, "t": ["a"]},
        "invalid three keys": {"k": THREE_LABELS},
        "invalid three items": {"t": ["a", "b", "c"]},
    },
    "pod_labels": {"valid one key": {"labels": {"a": "x"}}, "invalid three keys": {"labels": THREE_LABELS}},
    "chain": {
        "valid maps and property": {"mid": {"a": "x"}, "leaf": {"x": "s"}, "tagged": {"a": "x"}},
        "invalid three keys": {"mid": THREE_LABELS},
        "invalid three keys two levels down": {"tagged": THREE_LABELS},
        "invalid int property": {"leaf": {"x": 1}},
    },
    "closed": {"valid empty": {"labels": {}}, "invalid one key": {"labels": {"a": "x"}}},
    "closed_member": {"valid empty": {"labels": {}}, "invalid one key": {"labels": {"a": "x"}}},
    "chain_closed": {
        "valid empty closed leaf": {"closed_leaf": {}},
        "invalid one key closed leaf": {"closed_leaf": {"a": "x"}},
        "invalid one key under a closed middle": {"open_leaf": {"a": "x"}},
        "valid one key open middle": {"mid": {"a": "x"}},
        "invalid three keys open middle": {"mid": THREE_LABELS},
    },
    "max_properties": {"valid one key": {"labels": {"a": "x"}}, "invalid three keys": {"labels": THREE_LABELS}},
    "own_rule": {"valid one key": {"labels": {"a": "x"}}, "invalid two keys": {"labels": TWO_LABELS}},
    "openapi_closed": {"valid empty": {"labels": {}}, "invalid one key": {"labels": {"a": "x"}}},
    "two_roots": {
        "valid one key": {"both": {"a": "x"}, "mixed": {"a": "x"}, "grand": {"a": "x"}},
        "invalid three keys": {"both": THREE_LABELS},
        "invalid long key": {"both": {"abcd": "x"}},
        "invalid two keys of mixed": {"mixed": TWO_LABELS},
        "invalid long key of mixed": {"mixed": {"abcd": "x"}},
        "invalid long key of grand": {"grand": {"abcd": "x"}},
        "invalid three keys of grand": {"grand": THREE_LABELS},
    },
    "property_names_allof_ref": {
        "valid lower case key": {"a": "x"},
        "invalid empty map": {},
        "invalid upper case key": {"A": "x"},
    },
    "unevaluated": {
        "valid one key of a typed map": {"typed": {"a": "x"}},
        "invalid three keys of a typed map": {"typed": THREE_LABELS},
        "valid lower case key of a pattern map": {"pattern": {"a": "x"}},
        "invalid upper case key of a pattern map": {"pattern": {"A": "x"}},
        "valid empty map of named keys": {"names": {}},
        "invalid one key of named keys": {"names": {"a": "x"}},
        "valid one key through a middle": {"chain": {"a": "x"}},
        "invalid three keys through a middle": {"chain": THREE_LABELS},
    },
    "non_object_roots": {
        "valid one tag": {"closed_tags": ["x"], "sealed_tags": ["x"]},
        "invalid three tags": {"closed_tags": ["x", "y", "z"]},
        "invalid three sealed tags": {"sealed_tags": ["x", "y", "z"]},
        "valid short code": {"closed_code": "ab"},
        "invalid long code": {"closed_code": "abcd"},
    },
    "formatted_roots": {
        "valid date": {"closed_day": "2026-12-07"},
        "invalid date": {"closed_day": "not a date"},
        "invalid object for a date": {"closed_day": {}},
        "valid date-time": {"closed_moment": "2026-12-07T10:00:00Z"},
        "valid uuid": {"closed_id": "12345678-1234-5678-1234-567812345678"},
        "invalid uuid": {"closed_id": "x"},
        "valid kind": {"closed_kind": "a"},
        "invalid kind": {"closed_kind": "c"},
        "valid empty object of an untyped root": {"closed_untyped": {}},
        "invalid object of an untyped root": {"closed_untyped": {"a": 1}},
        "valid empty object of an object root": {"closed_thing": {}},
        "invalid key of an object root": {"closed_thing": {"name": "x"}},
        "valid empty object of a mapped root": {"closed_mapped": {}},
        "invalid key of a mapped root": {"closed_mapped": {"x": "a"}},
    },
}
"""The payloads ``Model`` of each input parses: the label says whether the schema accepts it."""
ROOT_MODEL_CLASS_BASES_OPEN_API_INPUTS = {"openapi_closed": "root_model_class_bases_closed.yaml"}
"""The OpenAPI documents of the cases, by input name; every other input is a JSON Schema of the root model bases."""
ROOT_MODEL_CLASS_BASES_OTHER_INPUTS = {
    "property_names_allof_ref": JSON_SCHEMA_DATA_PATH / "property_names_allof_ref.json"
}
"""The JSON Schemas of the cases outside the folder of the root model bases, by input name."""


def _root_model_class_bases_input(input_name: str) -> tuple[Path, Literal["openapi", "jsonschema"]]:
    """Return the path and the input file type of an input of ``ROOT_MODEL_CLASS_BASES_PAYLOADS``."""
    if openapi_input := ROOT_MODEL_CLASS_BASES_OPEN_API_INPUTS.get(input_name):
        return OPEN_API_DATA_PATH / openapi_input, "openapi"
    return (
        ROOT_MODEL_CLASS_BASES_OTHER_INPUTS.get(input_name, ROOT_MODEL_CLASS_BASES_PATH / f"{input_name}.json"),
        "jsonschema",
    )


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("wrapper", [USE_ROOT_MODEL_TYPE_ALIAS], id="wrapper-alias"),
        pytest.param("mixed", [USE_ROOT_MODEL_TYPE_ALIAS], id="mixed-alias"),
        pytest.param(
            "generic_base",
            [USE_ROOT_MODEL_TYPE_ALIAS, "--use-generic-base-class", "--extra-fields", "forbid"],
            id="generic_base-alias",
        ),
        pytest.param("pod_labels", [USE_ROOT_MODEL_TYPE_ALIAS], id="pod_labels-alias"),
        pytest.param("pod_labels", [], id="pod_labels-class"),
        pytest.param(
            "pod_labels",
            [USE_ROOT_MODEL_TYPE_ALIAS, "--use-generic-base-class", "--allow-population-by-field-name"],
            id="pod_labels-alias-generic_base",
        ),
        pytest.param("chain", [USE_ROOT_MODEL_TYPE_ALIAS], id="chain-alias"),
        pytest.param("closed", [USE_ROOT_MODEL_TYPE_ALIAS], id="closed-alias"),
        pytest.param("closed_member", [USE_ROOT_MODEL_TYPE_ALIAS], id="closed_member-alias"),
        pytest.param("chain_closed", [USE_ROOT_MODEL_TYPE_ALIAS], id="chain_closed-alias"),
        pytest.param("openapi_closed", [USE_ROOT_MODEL_TYPE_ALIAS], id="openapi_closed-alias"),
        *(
            pytest.param(
                "pod_labels", [USE_ROOT_MODEL_TYPE_ALIAS, "--extra-fields", extra], id=f"pod_labels-alias-extra_{extra}"
            )
            for extra in ("forbid", "ignore", "allow")
        ),
        pytest.param(
            "pod_labels",
            [USE_ROOT_MODEL_TYPE_ALIAS, "--allow-extra-fields", "--allow-population-by-field-name"],
            id="pod_labels-alias-allow_extra_fields",
        ),
        pytest.param(
            "pod_labels",
            [
                USE_ROOT_MODEL_TYPE_ALIAS,
                SCHEMA_VALIDATORS,
                "--use-generic-base-class",
                *("--extra-fields", "forbid"),
            ],
            id="pod_labels-alias-schema_validators-generic_base",
        ),
        pytest.param(
            "max_properties",
            [USE_ROOT_MODEL_TYPE_ALIAS, KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES, *("--extra-fields", "forbid")],
            id="max_properties-keep_classes-extra_forbid",
        ),
    ],
)
def test_root_model_classes_as_bases(tmp_path: Path, input_name: str, extra_args: list[str]) -> None:
    """Keep a root model class out of the bases and the generated base class Pydantic refuses for it (#7626).

    Under ``--use-root-model-type-alias`` a constrained root is a ``RootModel`` class, which Pydantic refuses as the
    base of a model with its own fields (``Wrapper``, the schema of #7626) or with another base (``Mixed``), and as a
    ``RootModel`` that takes the generated base class of ``--use-generic-base-class`` instead (``KeyPatternCount``,
    ``Tags``). Each such model kept that base until 0.104.0 and the module failed at import; now it takes its default
    base, as without ``--use-root-model-type-alias``, and the valid payloads parse. ``PodLabels``, an ``allOf`` of the
    map with only a description, stays ``class PodLabels(Labels)`` and keeps the map's values and count; without the
    option row ``legacy-configured-root-model-leaves-every-child`` makes it an empty ``class PodLabels(BaseModel)``,
    as in 0.104.0, which parses every map to ``{}``. Such a child is a root model class itself: under
    ``--use-generic-base-class`` it takes no generated base class beside ``Labels``, and in ``chain`` the model ``Leaf``
    with its own field takes its default base instead of ``Mid``, while ``Tagged`` stays a subclass of ``Mid`` two
    levels down; from 0.80.0 to 0.104.0 ``class Leaf(Mid)`` failed at import.

    Such a child writes no ``extra``, which Pydantic refuses on a root model class from 2.2 (#7629), as the root writes
    none: neither the ``additionalProperties: false`` of its schema (``closed``, an inline member in
    ``closed_member``, a link of a chain in ``chain_closed``, OpenAPI components in ``openapi_closed``), nor
    ``--extra-fields``, ``--allow-extra-fields`` (its other config items stay), nor the generated base class its
    schema validators base inherits under ``--use-generic-base-class`` (it writes the neutral ``extra=None``), nor
    ``--extra-fields`` on a map root that ``--keep-constrained-map-roots-as-classes`` keeps as a class
    (``max_properties``). From 0.80.0 each failed at import on Pydantic 2.2 and later; on 2.0 and 2.1 it imported and
    parsed as now, so a closed child still accepts the map's keys, which its schema rejects.
    """
    output_path = tmp_path / "model.py"
    input_path, input_file_type = _root_model_class_bases_input(input_name)
    run_main_and_assert(
        input_path=input_path,
        output_path=output_path,
        input_file_type=input_file_type,
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel"),
            *extra_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
        name="model",
    )
    with _generated_model(output_path, f"root_model_class_bases_{input_name}", "Model") as model:
        outcomes = "".join(
            f"Model {label}: {_outcome(model, payload)}\n"
            for label, payload in ROOT_MODEL_CLASS_BASES_PAYLOADS[input_name].items()
        )
    assert_output(outcomes, name="outcomes")


PYDANTIC_V2_BASE_MODEL = "pydantic_v2.BaseModel"
TYPED_DICT = "typing.TypedDict"
TYPE_ALIAS_OUTPUTS: dict[str, tuple[str, ...]] = {
    "dataclass": ("dataclasses.dataclass",),
    "typed_dict": (TYPED_DICT,),
    "msgspec": ("msgspec.Struct",),
    "pydantic_dataclass": ("pydantic_v2.dataclass",),
    "type_alias": (PYDANTIC_V2_BASE_MODEL, "--use-type-alias"),
}
"""The outputs that write a root model as a type alias, by case form: the output model type, then its options."""
FIELDLESS_CHILD_LONG_KEYS: dict[str, dict[str, object]] = {
    "pod_labels": {"invalid long key": {"labels": {"k" * 64: "x"}}},
    "chain": {"invalid long key two levels down": {"tagged": {"k" * 64: "x"}}},
}
"""Payloads with a key longer than the root's ``propertyNames`` allow, added to ``ROOT_MODEL_CLASS_BASES_PAYLOADS``."""


FORMATTED_ROOTS_MAPPING = ("--external-ref-mapping", "formatted_roots_shared.json=collections")
"""Map the document of ``MappedAlias`` in ``formatted_roots`` to ``collections``: its ``OrderedDict`` holds objects."""


def _fieldless_child_case(
    input_name: str, form: str, *extra_args: str, output_model_type: str = PYDANTIC_V2_BASE_MODEL
) -> object:
    """Return a case of ``test_keep_root_model_bases_of_fieldless_children``."""
    return pytest.param(input_name, output_model_type, list(extra_args), id=f"{input_name}-{form}")


def _decoded_outcome(output_model_type: str, model: type[object], payload: object) -> str:
    """Return what a payload decodes to, as ``_outcome`` does, by msgspec for the msgspec output."""
    if output_model_type != "msgspec.Struct":
        return _outcome(model, payload)
    try:
        decoded = msgspec.convert(payload, model)
    except msgspec.ValidationError as error:
        return f"rejected: {error}"
    return f"accepted {msgspec.to_builtins(decoded)!r} as {type(decoded).__name__}"


@pytest.mark.cli_doc(
    options=[KEEP_ROOT_MODEL_BASES_OF_FIELDLESS_CHILDREN],
    option_description="""Keep the root model of a model that inherits it and adds no field or other base.

A schema such as `PodLabels: {description: ..., allOf: [{$ref: Labels}]}` over a map whose keys `propertyNames`
constrains is a model that adds nothing to `Labels`. By default it is an empty class, `class PodLabels(BaseModel)`,
which parses every map to `{}` and keeps neither the values nor the key rules of `Labels`, as in 0.108.0. With this
option it stays `class PodLabels(Labels)`, a root model of the same values, as a root model class written under
`--use-root-model-type-alias` already does. An output whose root is a type alias (`dataclasses.dataclass`,
`typing.TypedDict`, `msgspec.Struct`, `pydantic_v2.dataclass`, `--use-type-alias`) writes the model as an alias of
that root, `PodLabels: TypeAlias = Labels`. The alias is the type of `Labels` and is checked as that type is: the
Pydantic outputs (a `TypeAliasType`) check the value type, the key length and the entry count, msgspec the value type
and the entry count, and dataclasses and `TypedDict` check nothing at run time. Under `--generate-schema-validators`
a rule of the model's own schema is kept in a root model class of the alias. A model whose own schema admits no key
of an object (`additionalProperties: false`, or `unevaluatedProperties: false` where no `allOf` member evaluates
other keys) is a class of its own, not a subclass or an alias of a root model whose value may be an object. Pydantic
models reject every key, as its schema does, and a `TypedDict` is written `closed=True` for the checkers that read
it, while dataclasses and msgspec ignore the keys a class does not declare and parse every map to an empty instance.
Its schema accepts `{}` only where the root allows an empty object (not under `minProperties: 1`), which the class
does not check. `--extra-fields forbid` does not
count. An `unevaluatedProperties: false` beside a map whose `additionalProperties` or `patternProperties` evaluate its
keys keeps the root, and so does any closing keyword over an array root or a scalar root (a string of any format, a
number, a boolean), whose values no property keyword constrains. A model with a field of its own keeps its default
base, which Pydantic requires beside a root model. The option does not apply to a model whose schema names another
base, such as `{allOf: [{$ref: A}, {$ref: B}]}` over two map roots: it is written as without the option, as an empty
class or, where a root model class written under `--use-root-model-type-alias` was its base already, as its
subclass, and takes no root the option keeps, which would drop the rules of the other.

Python code that uses such a model changes with it. Where the model becomes an alias it is no longer a class of its
own, and `isinstance(x, PodLabels)` raises `TypeError`. Calling it depends on the alias: an alias of
`dict[str, str]` (dataclasses, `TypedDict`, msgspec) returns `{}`, and a Pydantic `TypeAliasType` raises `TypeError`.
Where it stays a root model class it is built from the root value, `PodLabels(root={...})`, and no longer as an empty
model.""",
    input_schema="jsonschema/root_model_class_bases/pod_labels.json",
    cli_args=[KEEP_ROOT_MODEL_BASES_OF_FIELDLESS_CHILDREN],
    golden_output="main/jsonschema/root_model_type_alias_map_roots/keep_root_model_bases_of_fieldless_children[pod_labels-class].option.py",
    comparison_output=(
        "main/jsonschema/root_model_type_alias_map_roots/keep_root_model_bases_of_fieldless_children[pod_labels-class].default.py"
    ),
    related_options=[USE_ROOT_MODEL_TYPE_ALIAS, KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES],
)
@pytest.mark.parametrize(
    ("input_name", "output_model_type", "extra_args"),
    [
        _fieldless_child_case("pod_labels", "class"),
        _fieldless_child_case("pod_labels", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("pod_labels", "class-extra_forbid", "--extra-fields", "forbid"),
        _fieldless_child_case("max_properties", "class"),
        _fieldless_child_case("max_properties", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case(
            "max_properties", "alias-extra_forbid", USE_ROOT_MODEL_TYPE_ALIAS, *("--extra-fields", "forbid")
        ),
        _fieldless_child_case(
            "max_properties",
            "keep_classes",
            USE_ROOT_MODEL_TYPE_ALIAS,
            KEEP_CONSTRAINED_MAP_ROOTS_AS_CLASSES,
        ),
        _fieldless_child_case("chain", "class"),
        _fieldless_child_case("chain", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("chain_closed", "class"),
        _fieldless_child_case("chain_closed", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("closed", "class"),
        _fieldless_child_case("closed", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("closed", "alias-extra_forbid", USE_ROOT_MODEL_TYPE_ALIAS, *("--extra-fields", "forbid")),
        _fieldless_child_case("closed_member", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("openapi_closed", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("two_roots", "class"),
        _fieldless_child_case("two_roots", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("property_names_allof_ref", "class"),
        _fieldless_child_case("property_names_allof_ref", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("unevaluated", "class"),
        _fieldless_child_case("unevaluated", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("non_object_roots", "class"),
        _fieldless_child_case("non_object_roots", "alias", USE_ROOT_MODEL_TYPE_ALIAS),
        _fieldless_child_case("formatted_roots", "class", *FORMATTED_ROOTS_MAPPING),
        _fieldless_child_case("formatted_roots", "alias", USE_ROOT_MODEL_TYPE_ALIAS, *FORMATTED_ROOTS_MAPPING),
        _fieldless_child_case("formatted_roots", "type_alias", "--use-type-alias", *FORMATTED_ROOTS_MAPPING),
        _fieldless_child_case("own_rule", "class-validators", SCHEMA_VALIDATORS),
        _fieldless_child_case("own_rule", "alias-validators", USE_ROOT_MODEL_TYPE_ALIAS, SCHEMA_VALIDATORS),
        _fieldless_child_case("own_rule", "type_alias-validators", "--use-type-alias", SCHEMA_VALIDATORS),
        _fieldless_child_case("chain", "type_alias-validators", "--use-type-alias", SCHEMA_VALIDATORS),
        *(
            _fieldless_child_case(input_name, form, *extra_args, output_model_type=output_model_type)
            for input_name in (
                "pod_labels",
                "chain",
                "chain_closed",
                "closed",
                "max_properties",
                "two_roots",
                "property_names_allof_ref",
                "unevaluated",
                "non_object_roots",
            )
            for form, (output_model_type, *extra_args) in TYPE_ALIAS_OUTPUTS.items()
        ),
    ],
)
def test_keep_root_model_bases_of_fieldless_children(
    tmp_path: Path, input_name: str, output_model_type: str, extra_args: list[str]
) -> None:
    """Keep the root model base of a model that adds no field, opt-in (#7628).

    Each case generates without ``--keep-root-model-bases-of-fieldless-children`` (``default``) and with it
    (``option``); the stored outputs of a case the option does not change are one file. By default
    ``PodLabels``, an ``allOf`` of the map ``Labels`` with only a description, is an empty class that parses every map
    to ``{}`` and accepts the three keys ``maxProperties`` rejects, as in 0.108.0 (also ``Mid`` and ``Tagged`` of
    ``chain``, ``PodLabels`` of ``max_properties`` and ``Model`` of ``property_names_allof_ref``); with the option it
    stays ``class PodLabels(Labels)`` and parses the valid map to itself and rejects the invalid ones. Under
    ``--use-root-model-type-alias`` a root model class was the base of such a model already, so ``pod_labels`` and
    ``chain`` do not change there, whether or not ``--extra-fields forbid`` asks for the keys to be refused: the option
    does not read it. A model whose own schema forbids the other keys (``closed``, an inline member in
    ``closed_member``, ``ClosedLeaf`` and ``ClosedMid`` of ``chain_closed``, OpenAPI components in ``openapi_closed``)
    is a class of its own with ``extra='forbid'`` under every root model and accepts only ``{}``; before, under
    ``--use-root-model-type-alias``, it kept ``Labels`` as its base and accepted the keys its schema forbids, and
    ``OpenLeaf`` of ``chain_closed`` stays a subclass of ``ClosedMid``. A model whose schema names two root models
    as bases (``two_roots``) is written as without the option, which would otherwise keep the root it finds last and
    drop the rules of the other: ``Both`` (``Labels`` and ``ShortKeys``) and ``Grand``, whose first base ``MidKeys``
    holds ``ShortKeys`` with the option, stay empty classes, and under ``--use-root-model-type-alias`` ``Mixed`` stays
    the subclass of the root model class ``OneKey`` it is without the option.
    ``--keep-constrained-map-roots-as-classes`` already makes the root a class, so ``PodLabels`` of
    ``max_properties`` is the same with and without the option there. The option brings back the values and key rules
    of the root, not the rules of the other ``allOf`` members, so ``Model`` of ``property_names_allof_ref`` still
    accepts the empty map its ``minProperties`` rejects.

    ``unevaluatedProperties: false`` closes a model only where the schemas it evaluates evaluate no other key: in
    ``unevaluated`` the map roots whose ``additionalProperties`` (``SealedLabels``, ``SealedMid`` through ``Mid``) or
    ``patternProperties`` (``SealedPatternLabels``) evaluate their keys keep the root with the option and accept the
    one key, which the default rejects as a class with ``extra='forbid'`` (in the class form, and for the pattern map
    under ``--use-root-model-type-alias``) or parses to ``{}``, while ``SealedNamedKeys``, whose root's
    ``propertyNames`` evaluates no key, stays such a class and accepts only ``{}``. In ``non_object_roots`` the closing
    keywords
    constrain no value of an array (``ClosedTags``, ``SealedTags``) or a string root (``ClosedCode``), so the option
    keeps the root and accepts the valid list and string, which the default rejects where it writes the model as an
    empty class. So does a string of a format (``formatted_roots``: a date, a date-time and a uuid), whatever class
    the output writes for it: the option accepts the valid date and rejects the object, which the default accepts as
    an empty class. A root of an enum (``ClosedKind``) holds no object either, while an untyped root
    (``ClosedUntyped``), a root of an object model (``ClosedThing``) and a root of a class the type manager does not
    import itself (``ClosedMapped``, whose ``$ref`` ``--external-ref-mapping`` maps to ``collections.OrderedDict``) may
    hold one, so their closed children stay empty classes that accept only ``{}``.

    The outputs that write the root as a type alias (``TYPE_ALIAS_OUTPUTS``), which no class inherits, write such a
    model as an alias of the root with the option, ``PodLabels: TypeAlias = Labels``, or ``TypeAliasType`` for
    Pydantic, where by default it is an empty class that parses every map to ``{}``: it holds the root's values and
    rules, so the Pydantic outputs reject the three keys and the key longer than ``propertyNames`` allows, and msgspec
    rejects the three keys, while the dataclass and ``TypedDict`` outputs, which check no constraint, keep the keys.
    In ``chain`` ``Mid`` and ``Tagged`` become aliases and ``Leaf``, which has a field, loses its base ``Mid``; in
    ``two_roots`` ``MidKeys`` becomes an alias of ``ShortKeys`` while ``Both``, ``Mixed`` and ``Grand`` stay empty
    classes. A model whose schema forbids the other keys stays a class (``closed``, ``ClosedLeaf`` of
    ``chain_closed``).

    Under ``--generate-schema-validators`` the rules of the model go with it: ``PodLabels`` of ``own_rule``, which adds
    its own ``maxProperties: 1``, and ``Mid`` of ``chain``, whose rule repeats the one of ``Labels``, are written as
    ``RootModel`` classes of the alias with their rule (``--use-type-alias``), so the one key is accepted and the two
    keys are rejected, as the class and ``--use-root-model-type-alias`` forms do.

    Pydantic validates a ``typing.TypedDict`` only from Python 3.12 on, so the ``TypedDict`` cases decode their
    payloads there (``typed-dict-validation``) and compare only the generated outputs before.
    """
    input_path, input_file_type = _root_model_class_bases_input(input_name)
    decodes = output_model_type != TYPED_DICT or holds("typed-dict-validation")
    outcomes = ""
    for name, option_args in (("default", []), ("option", [KEEP_ROOT_MODEL_BASES_OF_FIELDLESS_CHILDREN])):
        output_path = tmp_path / f"{name}.py"
        run_main_and_assert(
            input_path=input_path,
            output_path=output_path,
            input_file_type=input_file_type,
            extra_args=[
                *("--output-model-type", output_model_type),
                *extra_args,
                *option_args,
                *("--formatters", "builtin", "--disable-timestamp"),
            ],
            name=name,
        )
        if not decodes:
            continue
        with _generated_model(output_path, f"keep_root_model_bases_{input_name}_{name}", "Model") as model:
            outcomes += f"{name}\n" + "".join(
                f"Model {label}: {_decoded_outcome(output_model_type, model, payload)}\n"
                for label, payload in {
                    **ROOT_MODEL_CLASS_BASES_PAYLOADS[input_name],
                    **FIELDLESS_CHILD_LONG_KEYS.get(input_name, {}),
                }.items()
            )
    if decodes:
        assert_output(
            outcomes,
            name="outcomes",
            varies_with=("typed-dict-validation",) if output_model_type == TYPED_DICT else (),
        )
