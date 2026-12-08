"""The singular names of item models are the singulars inflect 7.5.0 gives, from dcg's port of its ``singular_noun``.

inflect is the oracle: the test group installs the version the port was taken from. Its type checks are suppressed,
as dcg's private import of inflect left them out, so that a word inflect's checks refuse still compares the rules.
"""

from __future__ import annotations

from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import inflect
import pytest
from typeguard import suppress_type_checks

from datamodel_code_generator.reference import get_singular_name

if TYPE_CHECKING:
    from collections.abc import Callable

WORDS_PATH = Path(__file__).parent / "data" / "singular_noun"
NO_SINGULAR = "<no singular>"
"""The suffix ``get_singular_name`` appends to a word without a singular in this test, apart from every word."""

EDGE_WORDS = (
    "",
    "   ",
    "  Cats ",
    "cats\ndogs",
    "Cats|Dogs",
    "big cats|dogs",
    "cats|big dogs",
    "pair of tuna",
    "big pairs of tuna",
    "big red tuna",
    "I cats",
    "a- -of-b",
    "I",
    "We",
    "THEM",
    "With Them",
    "to  them",
)
"""Texts no word list holds: surrounding or inner whitespace, ``|`` alternatives, the words inflect fails on."""


def _words(name: str) -> list[str]:
    """Return the words of the word list ``name``, one per line."""
    return WORDS_PATH.joinpath(name).read_text(encoding="utf-8").splitlines()


def _outcome(function: Callable[[str], str], word: str) -> str:
    """Return the singular ``function`` gives ``word``, or the exception it raises, as text."""
    try:
        return repr(function(word))
    except (IndexError, TypeError) as error:
        return f"{type(error).__name__}: {error}"


@pytest.mark.allow_direct_assert(
    "a word answered unlike inflect fails on its own, never through a stored output a fix run accepts"
)
@pytest.mark.parametrize(
    "words",
    [
        pytest.param(_words("harvested_words.txt"), id="harvested"),
        pytest.param(_words("inflect_vocabulary.txt"), id="inflect-tests"),
        pytest.param(_words("table_words.txt"), id="tables"),
        pytest.param(list(EDGE_WORDS), id="edge"),
    ],
)
def test_singular_noun_matches_inflect(words: list[str]) -> None:
    """Every word gets inflect 7.5.0's singular, its ``False`` or its exception.

    ``harvested`` holds the names dcg singularized on its tests and a public corpus of schemas; ``inflect-tests``
    the words of inflect's own tests (``inflections.txt`` and the literals of its test modules); ``tables`` each entry
    of the tables inflect's singular reads, as written, capitalized, in upper case and after a word (``MyBuses``).
    """
    assert version("inflect") == "7.5.0"
    engine = inflect.engine()

    def inflect_singular_name(word: str) -> str:
        return singular if (singular := engine.singular_noun(word)) is not False else f"{word}{NO_SINGULAR}"

    def singular_name(word: str) -> str:
        return get_singular_name(word, NO_SINGULAR)

    with suppress_type_checks():
        differing = [
            (word, ours, theirs)
            for word in words
            if (ours := _outcome(singular_name, word)) != (theirs := _outcome(inflect_singular_name, word))
        ]
    assert differing == []
