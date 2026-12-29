"""Tag a variant of a discriminated union by the schema the union lists for it, opt-in (#8397, #8432)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import msgspec
import pydantic
import pytest
from jsonschema import Draft202012Validator

from tests.conftest import assert_output, capture_warnings
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, _model_json_validator, run_main_case

if TYPE_CHECKING:
    from pathlib import Path

DATA = JSON_SCHEMA_DATA_PATH / "tag_variants_by_listed_schema"
OPTION = "--tag-variants-by-listed-schema"
OPTION_SETS = {"released": (), "tagged": (OPTION,)}
COMMON_ARGS = ("--formatters", "builtin", "--disable-timestamp")
PYDANTIC = ("--output-model-type", "pydantic_v2.BaseModel")
COLLAPSED = (*PYDANTIC, "--collapse-root-models")
REUSED = (*PYDANTIC, "--reuse-model", "--collapse-reuse-models")
STRUCTS = ("--output-model-type", "msgspec.Struct", "--collapse-root-models", "--use-msgspec-tagged-unions")


def _kinds(name: str, *kinds: object, **others: object) -> tuple[dict[str, object], ...]:
    """Return a document of each kind for a property that holds a list of variants."""
    return tuple({name: [{"kind": kind, **others}]} for kind in kinds)


def _types(**types: tuple[str, ...]) -> tuple[dict[str, object], ...]:
    """Return a document of each type for each property that holds a variant."""
    return tuple({name: {"type": type_}} for name, names in types.items() for type_ in names)


ZOO = (*_kinds("animals", "cat", "Cat", "dog"), {"animals": [None]})
SHOP = (*_kinds("pets", "cat", "dog", "cow", age=1), {"featured": {"kind": "cat", "age": 1}})
OWNER = tuple({name: {"kind": kind}} for name in ("pet", "friend") for kind in ("cat", "tom", "Cat", "lion"))
CLINIC = (
    *_kinds("patients", "cat", "kitty", "Cat"),
    *_kinds("guests", "cat", "kitty"),
    *_kinds("strays", "lynx", "wolf"),
    *_kinds("birds", "parrot", "bird", "macaw"),
    *({name: {"kind": kind}} for name in ("keeper", "visitor") for kind in ("lion", "Lion", "wolf")),
)
NUMBERED = (
    *_kinds("animals", 1, 3, 2, "1"),
    {"animals": [{"lives": 9}]},
    *({"favorite": favorite} for favorite in ({"kind": 1}, {"kind": 1, "name": "Tom"}, {"name": "Tom"})),
)
ORDER = _types(
    method=("card", "visa"),
    detail=("card", "visa"),
    gift=("voucher", "code"),
    reward=("voucher", "code"),
)
KENNEL = tuple(
    {name: {"animal-type": type_}}
    for name, type_ in (("pack", "fox"), ("pack", "wolf"), ("lone", "vixen"), ("lone", "wolf"))
)
PAYOUT = _types(account=("bank", "transfer"))
CAMERA = ({}, {"lens": {}}, {"flash": {}}, *_types(lens=("prime", "Prime"), flash=("strobe", "Strobe")))
ARCHIVE = (
    {"releases": [None]},
    *_kinds("releases", 1.5, "Draft"),
    *_kinds("editions", 1.5, 2, "Print"),
    *_kinds("notes", 0.5),
    {"switches": [{"kind": True}]},
    *_kinds("switches", "Switch"),
)
GALLERY = (
    *({"painting": {"kind": kind}} for kind in ("portrait", "Portrait")),
    {"work": {"kind": "portrait"}},
    {"work": {"kind": {"material": "stone"}}},
    {"work": {"kind": ["glass", "stone"]}},
)
VENUE = (
    *({"seat": {"serial": serial}} for serial in (7, 2**64, "Seat")),
    *({"lamps": [{"serial": serial}]} for serial in (7, 2**64, "Lamp")),
)
MENU = (
    {},
    *({"meals": [{"course": course}]} for course in (1, "Soup")),
    {"breakfast": {"kind": 1}},
)
AVIARY = ({"finch": {}}, *_types(owl=("owl",), finch=("finch",)))
DRAWING = (
    *({"figure": {"kind": "circle", "shape": shape}} for shape in ("round", "Circle")),
    *({"outline": {"kind": "circle", "shape": shape}} for shape in ("round", "Circle")),
    *_types(border=("line",), frame=("line", "rule"), corner=("line", "rule")),
)


def _reading(model: type, payload: str) -> str:
    """Return how a generated model reads a JSON document."""
    try:
        if issubclass(model, msgspec.Struct):
            return repr(msgspec.json.decode(payload, type=model))
        return repr(_model_json_validator(model)(payload))
    except (pydantic.ValidationError, msgspec.ValidationError):
        return "refused"


def _generate_and_read(
    tmp_path: Path, file_name: str, args: tuple[str, ...], documents: tuple[dict[str, object], ...]
) -> None:
    """Generate the models without the option and with it, and record the warnings and how both read each document."""
    schema = json.loads((DATA / file_name).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    lines = {
        payload: [f"{payload} ({'valid' if validator.is_valid(json.loads(payload)) else 'invalid'})\n"]
        for payload in map(json.dumps, documents)
    }
    warned: list[str] = []
    for name, option in OPTION_SETS.items():
        output_path = tmp_path / f"{name}.py"
        with capture_warnings(UserWarning) as recorded:
            run_main_case(output_path, DATA / file_name, "jsonschema", [*args, *COMMON_ARGS, *option], name=name)
        warned.extend(f"{name} warns: {warning.message}\n" for warning in recorded)
        with _generated_model(output_path, f"tag_variants_{name}", schema["title"]) as model:
            for payload, words in lines.items():
                words.append(f"  {name}: {_reading(model, payload)}\n")
    assert_output("".join((*warned, *(line for words in lines.values() for line in words))), name="readings")


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Tag a variant of a discriminated union also by the schema the union lists for it.

With the option no class loses a name it is tagged by, except a msgspec Struct, which has one tag. All other models
still read every document they read without it.

A discriminated union can list a schema that is not the one its class is generated for: a nullable schema or an alias
of it, an inline variant, or a duplicate that `--reuse-model` replaced. The mapping keys then name the listed schema,
and the class does not get them. It is tagged by its own name, or by an internal path of the generator that no document
carries, so the union refuses the documents that its mapping selects the class by. With this option:

- The keys that name a nullable schema or an alias join the tags of the class. They come first and the class name last,
  as in `Literal['cat', 'tom', 'Cat']`, if every union lists the class through such a schema and names it by a key, and
  the class name is no key or tag in these unions. Otherwise the tags the class has come first.
- An internal path gives way to the mapping keys that name the listed schema, or else to the name of that schema, or
  else to the class name. All unions that list the class count.
- A key that another variant of one of these unions has too is not taken, nor one that a `Literal` cannot hold, such as
  `1.5` of a `number`, or in a msgspec Struct `true` and an integer beyond 64 bits.
- A default that `--use-one-literal-as-default` writes is the first tag, so an object built without a tag is written
  with the key. A default of the schema stays if it is a tag.
- A msgspec Struct takes the first tag. Where that is a key, the class name is refused: `{"kind": "Cat"}`, where the
  mapping says `cat`. A property with `default: {"kind": "Cat"}` is not read by it either: a document that leaves the
  property out is refused, or the property holds the plain `dict`. A warning names each such Struct with the tags it
  does not read. Where another Struct tagged by the same property keeps a text tag, the Struct takes no integer key, as
  msgspec refuses a union that mixes the two.

A class tagged by an internal path refused every document that carries a tag. In a union without a discriminator, such
as `anyOf` of a model and any object, a document can therefore be read as the model where it was read as a `dict` or as
another model.

The option is on in the presets dated 20261229. Without it the output is unchanged, as in 0.118.0.""",
    input_schema="jsonschema/tag_variants_by_listed_schema/zoo.json",
    cli_args=[*COLLAPSED, OPTION],
    golden_output="main/jsonschema/tag_variants_by_listed_schema/tag_variants_by_listed_schema[inline-variant].tagged.py",
    comparison_output=(
        "main/jsonschema/tag_variants_by_listed_schema/tag_variants_by_listed_schema[inline-variant].released.py"
    ),
)
@pytest.mark.parametrize(
    ("file_name", "args", "documents"),
    [
        pytest.param("zoo.json", COLLAPSED, ZOO, id="inline-variant"),
        pytest.param("shop.json", (*PYDANTIC, "--reuse-model"), SHOP, id="reused-variants"),
        pytest.param("shop.json", REUSED, SHOP, id="collapsed-reused-variants"),
        pytest.param(
            "owner.json",
            COLLAPSED,
            OWNER,
            id="nullable-variant",
        ),
        pytest.param(
            "event.json",
            COLLAPSED,
            ({"payload": {"animals": [{"kind": "cat", "lives": 9}]}}, {"payload": {"other": 1}}),
            id="known-or-any-object",
        ),
        pytest.param("shared_variants.json", COLLAPSED, CLINIC, id="shared-variants"),
        pytest.param("numbered.json", (*COLLAPSED, "--use-one-literal-as-default"), NUMBERED, id="integer-keys"),
        pytest.param("numbered.json", (*COLLAPSED, "--generate-schema-validators"), NUMBERED, id="schema-validators"),
        pytest.param("order.json", COLLAPSED, ORDER, id="class-name-as-key"),
        pytest.param(
            "stream.json",
            COLLAPSED,
            _types(created=("Created", "Created1"), closed=("Finished", "Closed")),
            id="names-without-keys",
        ),
        pytest.param(
            "depot.json",
            REUSED,
            _types(sold=("bike",), bought=("bike",), rented=("Truck",)),
            id="replaced-duplicates",
        ),
        pytest.param(
            "shelter.json",
            COLLAPSED,
            _types(resident=("cat", "dog"), patient=("cat",), guest=("bunny", "rabbit"), newcomer=("bunny", "rabbit")),
            id="nested-unions",
        ),
        pytest.param("kennel.json", COLLAPSED, KENNEL, id="key-listed-for-a-sibling"),
        pytest.param("camera.json", (*COLLAPSED, "--use-one-literal-as-default"), CAMERA, id="defaults"),
        pytest.param("archive.json", COLLAPSED, ARCHIVE, id="keys-no-literal-holds"),
        pytest.param("archive.json", STRUCTS[:3], ARCHIVE, id="keys-no-struct-literal-holds"),
        pytest.param("venue.json", STRUCTS[:3], VENUE, id="key-beyond-the-integers-of-a-struct"),
        pytest.param("gallery.json", COLLAPSED, GALLERY, id="constants-that-are-no-tags"),
    ],
)
def test_tag_variants_by_listed_schema(
    tmp_path: Path, file_name: str, args: tuple[str, ...], documents: tuple[dict[str, object], ...]
) -> None:
    """Read the documents that the mapping of a union selects a variant by, and refuse none that a model read before.

    The mapping of ``zoo.json`` names a nullable schema, whose object has no name, so its class held an internal path
    (#8397); so did the second list of inline variants of ``shop.json`` that reuse replaced. ``owner.json`` names a
    nullable schema that holds a named one (#8432): its keys come before its class name, which is read as before. The
    model of ``event.json`` reads a document that was a dict. In ``shared_variants.json`` ``Cat`` takes the keys of both
    its unions but ``wolf``, which ``Wolf`` has, ``Parrot`` keeps the values its enum fixes, and ``Lion`` keeps its name
    before the key of its alias, as another union lists it by its name. The keys of ``numbered.json`` are integers, and
    a default that was the replaced tag becomes the first key.

    The class names of ``order.json`` are keys, one of the class itself (``card``) and one of a sibling (``voucher``),
    so they stay first. No key names the schemas of ``stream.json``: ``Finished`` gives its own name, not the one of
    the schema it is an alias of, and ``Created`` is the key of its next version, so the class name is the tag. Reuse
    replaces the inline variants of ``depot.json``, and the class that stays takes their keys, without a warning that a
    union cannot read it. In ``shelter.json`` a union holds another one, whose variants its nullable schemas do not
    name. In ``kennel.json`` ``wolf`` names ``Dog`` in another union, so ``Fox`` does not take it. In ``camera.json``
    the default ``Prime`` of the schema stays, and the one the generator wrote for ``Strobe`` is the key.

    A ``Literal`` holds no number with a fraction, and none of a msgspec Struct a boolean, so such keys of
    ``archive.json`` are no tags, and ``Print`` takes ``2`` only. Nor is a tag the object or the array that is the
    constant of a sibling in ``gallery.json``.
    """
    _generate_and_read(tmp_path, file_name, args, documents)


@pytest.mark.parametrize(
    ("file_name", "args", "documents"),
    [
        pytest.param(
            "enum_value_of_a_sibling.json",
            PYDANTIC,
            ({"b": {"kind": "dog"}},),
            id="enum-value-of-a-sibling",
        ),
        pytest.param("equal_internal_paths.json", COLLAPSED, ({"c": {"kind": "cat"}},), id="equal-internal-paths"),
        pytest.param("union_beside_any.json", REUSED, ({"b": {"kind": "cat"}},), id="union-beside-any"),
        pytest.param(
            "nested_union_without_keys.json",
            (*COLLAPSED, "--use-one-literal-as-default"),
            ({"a": {}}, {"a": {"kind": "Parrot"}}),
            id="nested-union-without-keys",
        ),
        pytest.param(
            "key_of_a_twin_schema.json",
            REUSED,
            ({"c": {"kind": "lion", "age": 1}},),
            id="key-of-a-twin-schema",
        ),
        pytest.param("key_of_a_sibling.json", REUSED, ({"b": {"kind": "dog"}},), id="key-of-a-sibling"),
        pytest.param(
            "value_a_sibling_admits.json",
            COLLAPSED,
            ({"c": {"kind": "cat"}}, {"c": {"kind": "lion"}}),
            id="value-a-sibling-admits",
        ),
        pytest.param("porch.json", COLLAPSED, _types(visitor=("cat", "fox")), id="plain-union"),
        pytest.param("aviary.json", COLLAPSED, AVIARY, id="tag-field-of-a-base"),
        pytest.param(
            "aviary.json",
            ("--output-model-type", "dataclasses.dataclass", "--collapse-root-models", "--force-optional"),
            AVIARY,
            id="optional-tag",
        ),
        pytest.param("unnamed_variants.json", (*PYDANTIC, "--reuse-model"), ({"a": {"kind": "dog"}},), id="unnamed"),
    ],
)
def test_unions_keep_their_form(
    tmp_path: Path, file_name: str, args: tuple[str, ...], documents: tuple[dict[str, object], ...]
) -> None:
    """Keep which unions write ``discriminator=`` and which variant each document selects.

    The tags are replaced after every union is settled, so a union that was plain stays plain, as the one of two inline
    variants with equal paths does, and no variant takes a value a sibling admits or the key of its twin. The variants
    of ``porch.json``, whose union with a string is plain, have no tag and get none, so they read any type as before.
    The schemas of ``aviary.json`` fix the tags: ``Owl`` inherits its tag field, and the one of ``Finch`` gets no
    default where it is optional. No key and no name is left for the variants of ``unnamed_variants.json``, which are
    tagged by their class names.
    """
    _generate_and_read(tmp_path, file_name, args, documents)


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_mapping_to_another_file(output_file: Path, option_set: str) -> None:
    """Take the key that names the listed schema, not the one that names a schema of that name in another file."""
    run_main_case(
        output_file,
        DATA / "mapping_to_another_file" / "zoo.json",
        "jsonschema",
        [*COLLAPSED, *COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("output_model_type", ["dataclasses.dataclass", "typing.TypedDict"])
def test_other_outputs(output_file: Path, output_model_type: str, option_set: str) -> None:
    """Write the keys in the ``Literal`` of a dataclass and a TypedDict."""
    run_main_case(
        output_file,
        DATA / "numbered.json",
        "jsonschema",
        ["--output-model-type", output_model_type, "--collapse-root-models", *COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_dotted_names(output_dir: Path, option_set: str) -> None:
    """Join the key of a nullable schema to a tag of the same schema type, where its union is in an earlier module."""
    output_dir.mkdir()
    run_main_case(output_dir, DATA / "fleet.json", "jsonschema", [*COLLAPSED, *COMMON_ARGS, *OPTION_SETS[option_set]])


@pytest.mark.parametrize(
    ("file_name", "documents"),
    [
        pytest.param("owner.json", OWNER, id="nullable-variant"),
        pytest.param("payout.json", PAYOUT, id="class-name-as-key"),
        pytest.param("camera.json", CAMERA, id="defaults"),
        pytest.param("room.json", ({}, *_types(ceiling=("bulb",))), id="default-of-the-class"),
        pytest.param("drawing.json", DRAWING, id="two-tag-fields"),
        pytest.param("venue.json", VENUE, id="key-beyond-the-integers-of-a-struct"),
        pytest.param("menu.json", MENU, id="integer-key-beside-a-text-tag"),
    ],
)
def test_struct_takes_the_first_tag(tmp_path: Path, file_name: str, documents: tuple[dict[str, object], ...]) -> None:
    """Tag a msgspec Struct, which has one tag, by the first of its tags.

    A key takes the place of the class name in ``owner.json``, ``camera.json`` and ``room.json``. The defaults of the
    last two carry the class name: ``kit``, typed by a union, then holds the plain ``dict``, and a document without
    ``ceiling``, typed by the class, is refused. A class name that is a key stays (``payout.json``). ``Circle`` of
    ``drawing.json`` is tagged by ``kind``, so its field ``shape`` holds both tags, and ``Line`` has only ``line``: the
    warning names the union that maps ``rule`` to it. msgspec takes no integer beyond 64 bits as a tag, so the next key
    of ``venue.json`` is the first. The inline variant of ``meals`` in ``menu.json`` has no key, so ``Soup`` keeps
    its text tag too, while ``Tea``, tagged by another property, takes its integer key.
    """
    _generate_and_read(tmp_path, file_name, STRUCTS, documents)
