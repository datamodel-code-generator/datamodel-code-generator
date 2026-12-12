"""msgspec output beside a standard-library class msgspec does not constrain (#7870) or decode in a union (#7860).

The warnings about unions that also hold ``typing.Any`` follow what msgspec refuses there (#7993).
"""

from __future__ import annotations

import json
import sys
import warnings
from typing import TYPE_CHECKING

import msgspec
import pytest

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

ARGS = ("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp")
OPTION_SETS = {
    "plain": ("--target-python-version", "3.11"),
    "standard": ("--preset", "standard-py311-20261208"),
}
META_MODULE = "msgspec_meta_on_standard_classes_model"
META_DOCUMENTS = (
    ("valid", {"ratio": "1/2", "share": 0.5, "limit": "3", "channel": "app", "status": 200, "code": "abc", "count": 5}),
    ("ratio beyond maximum", {"ratio": "11"}),
    ("limit beyond maximum", {"limit": "11"}),
    ("status beyond maximum", {"status": 500}),
    ("code beyond maxLength", {"code": "abcd"}),
    ("count beyond maximum", {"count": 11}),
)


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_meta_on_standard_classes(output_file: Path, monkeypatch: pytest.MonkeyPatch, option_set: str) -> None:
    """Leave out a keyword msgspec.Meta does not take on a standard-library class the msgspec type table does not list.

    ``Fraction`` (by ``x-python-type`` beside ``maximum`` on a string and ``minimum`` on a number, and as the type
    alias ``Limit``), ``Logger`` beside ``minLength`` and ``HTTPStatus`` (by ``customTypePath``) beside ``maximum`` were
    written as ``Annotated[<class>, Meta(...)]``, which msgspec refuses when a decoder is built, so every decode
    failed. Each is now written without the keyword, with the warning a known class gets. ``Limit`` stays an alias
    under the standard preset, which collapses root models, as the constraint on it kept it named before.
    ``typing.Text`` and ``int`` keep their keywords, which msgspec checks. Only the ``Meta`` the field writes leaves
    the keyword out, not the type manager every output shares: there the field's constraints split by kind would drop
    a keyword of another kind silently, and the standard preset would then inline ``Limit``, whose import breaks.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "msgspec_meta_on_standard_classes.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[*ARGS, *OPTION_SETS[option_set]],
        )
    assert_output(
        "".join(sorted({f"{record.message}\n" for record in recorded if record.category is UserWarning})),
        name="warnings",
    )
    with _generated_model(output_file, META_MODULE, "Reading") as model:
        decoder = msgspec.json.Decoder(model, dec_hook=_construct)
        verdicts = "".join(f"{label}: {_verdict(decoder, document)}\n" for label, document in META_DOCUMENTS)
        verdicts += f"alias Limit: {'written' if hasattr(sys.modules[META_MODULE], 'Limit') else 'missing'}\n"
    assert_output(verdicts, name="payloads")


UNION_MODULE = "msgspec_unions_of_standard_classes_model"
UNION_MODELS = (
    "PathOrInt",
    "PathIntOrNull",
    "PathOrAddress",
    "PathItems",
    "PathOrPoint",
    "OrderedOrInt",
    "PathAnnotation",
    "MomentAnnotation",
    "MappingAnnotation",
    "PathOrNull",
    "PathListOrInt",
    "StatusOrText",
    "AliasOrText",
    "FractionOrInt",
    "LoggerOrInt",
)


def test_msgspec_unions_of_standard_classes(output_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Warn about a union msgspec refuses because it holds a standard-library class msgspec has no decoder for.

    msgspec holds such a class (``Path``, the ``ipaddress`` classes, ``OrderedDict``) in a union only beside None, so
    ``Path | int``, ``Path | IPv4Address``, ``Path`` beside a Struct, in a list, through a type alias or written as the
    ``x-python-type`` annotation ``pathlib.Path | int`` raised TypeError when a decoder was built, with no warning.
    Each now warns; the annotation ``str | datetime.datetime`` warns like the same union written in the schema.
    ``Path | None``, ``list[Path] | int``, the annotation ``typing.Dict[str, int] | int``, the Enum ``HTTPStatus | str``
    and a user alias of int beside str build and stay unwarned. ``Fraction`` and ``Logger`` are classes the generator
    does not know, like a user's class, so their unions stay unwarned although msgspec refuses them too.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "msgspec_unions_of_standard_classes.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[*ARGS, *OPTION_SETS["plain"]],
        )
    assert_output(
        "".join(sorted({f"{record.message}\n" for record in recorded if record.category is UserWarning})),
        name="warnings",
    )
    with _generated_model(output_file, UNION_MODULE, "Unions"):
        decoders = "".join(
            f"{name}: {_decoder_build(getattr(sys.modules[UNION_MODULE], name))}\n" for name in UNION_MODELS
        )
    assert_output(decoders, name="decoders")


ANY_MODULE = "msgspec_unions_beside_any_model"
ANY_MODELS = (
    "AddressOrAny",
    "PathIntOrAny",
    "PathIntAnnotationOrAny",
    "PathAnyAnnotation",
    "AnyBeforeClasses",
    "UuidTextOrAny",
    "MapPointOrAny",
    "PointLineOrAny",
    "LevelTextOrAny",
    "NestedTextOrAny",
    "ListsAfterAny",
    "AnyBeforePathList",
    "PathMapBeforeAny",
    "NestedPathList",
    "PathList",
    "PathAddressOrAny",
    "MapsOrAny",
    "ListsOrAny",
    "LevelSizeOrAny",
)


def test_msgspec_unions_beside_any(output_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Warn about a union that also holds Any only where msgspec refuses it.

    msgspec reads the members of a union in written order and decodes the union as Any from ``typing.Any`` on, so it
    builds ``IPv4Address | Any``, ``Path | int | Any`` (also with ``Path | int`` written as one annotation), ``Path |
    Any``, ``Any | Path | IPv4Address``, ``UUID | str | Any``, a map beside a Struct, two Struct types that are not
    tagged, an Enum beside ``str``, ``UUID | str`` written as a union of its own beside Any and two arrays after
    Any. It skips the item and value types of containers on either side of Any, even in a nested union. Without Any,
    it refuses a list whose items are Path or int. Before Any it still refuses a second class it has no decoder
    for, map, array or Enum of str values. The pairs of such classes, maps, arrays and Enums keep their warning.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "msgspec_unions_beside_any.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[*ARGS, *OPTION_SETS["plain"]],
        )
    assert_output(
        "".join(sorted({f"{record.message}\n" for record in recorded if record.category is UserWarning})),
        name="warnings",
    )
    with _generated_model(output_file, ANY_MODULE, "OpenUnions"):
        decoders = "".join(f"{name}: {_decoder_build(getattr(sys.modules[ANY_MODULE], name))}\n" for name in ANY_MODELS)
    assert_output(decoders, name="decoders")


def _decoder_build(model: type) -> str:
    """Return whether msgspec builds a JSON decoder of a model."""
    try:
        msgspec.json.Decoder(model)
    except TypeError:
        return "refused"
    return "built"


def _construct(type_: type, value: object) -> object:
    """Build a class msgspec has no decoder for from its JSON value."""
    return type_(value)


def _verdict(decoder: msgspec.json.Decoder[object], document: object) -> str:
    """Return whether the decoder accepts a JSON document."""
    try:
        decoder.decode(json.dumps(document))
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
