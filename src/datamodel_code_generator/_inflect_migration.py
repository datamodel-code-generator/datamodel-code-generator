"""The item names an install writes while inflect leaves the dependencies, and the notice of those that change.

Item model names come from the built-in rules (``_singular_noun``), which are those of inflect 7.5.0. Until inflect
leaves the dependencies, in the first release on or after 2027-02-12, an install whose inflect gives other names
keeps them: inflect 7.6.0 and later get the built-in rules that keep a word with no plural form, and inflect before
5.6.2 gets its own answers. Every other install, and one without inflect, gets the built-in rules and never imports
inflect. The installed version is read only where ``--keep-singular-words-in-item-names`` is not set. A generation
warns once of the names that change when the built-in rules replace the installed inflect's
(``behavior.inflect-singular-names``).

The removal deletes this module whole.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from importlib import import_module
from importlib.metadata import distributions
from operator import attrgetter
from typing import TYPE_CHECKING, Final, Literal

from datamodel_code_generator._singular_noun import singular_noun, singular_noun_keeping_singular_words
from datamodel_code_generator.deprecations import _dependency_version_is_legacy, warn_deprecated

if TYPE_CHECKING:
    from collections.abc import Mapping

    from datamodel_code_generator._singular_noun import SingularNoun

_BUILT_IN_RULES_VERSION: Final = "7.5.0"
"""The inflect whose rules the built-in rules are: an install without inflect names item models as one of it does."""
_KEEPS_SINGULAR_WORDS_FROM: Final = (7, 6, 0)
"""The first inflect that keeps a word ending in ``ss`` and seven more uncountable endings as their own singular."""
_BUILT_IN_FROM: Final = (5, 6, 2)
"""The first inflect whose singulars are those of the built-in rules on every name dcg singularizes."""


def installed_singular_noun() -> SingularNoun:
    """Return the singular the inflect installed on ``sys.path`` names item models by today."""
    return _installed_singular_noun(tuple(sys.path))


@lru_cache(maxsize=1)
def _installed_singular_noun(path: tuple[str, ...]) -> SingularNoun:
    """Return the singular the inflect installed on ``path`` names item models by today.

    inflect 7.6.0 and later: the built-in rules that keep singular words; before 5.6.2: inflect itself; another
    version, or none: the built-in rules.
    """
    found = distributions(name="inflect", path=list(path))
    inflect_version = next(map(attrgetter("version"), found), _BUILT_IN_RULES_VERSION)
    if not _dependency_version_is_legacy(inflect_version, _KEEPS_SINGULAR_WORDS_FROM):
        return singular_noun_keeping_singular_words
    if _dependency_version_is_legacy(inflect_version, _BUILT_IN_FROM):
        return _inflect_singular_noun
    return singular_noun


def _inflect_singular_noun(text: str) -> str | Literal[False]:
    """Return the singular the installed inflect gives ``text``."""
    return import_module("inflect").engine().singular_noun(text)


def warn_singular_name_changes(changes: Mapping[str | None, Mapping[str, tuple[str, str]]]) -> None:
    """Warn of the names whose item model the built-in rules name otherwise: each with its name now and then.

    ``changes`` holds them by the path of the model that asked for each (``ModelResolver.singular_name_changes``).
    """
    if named := {name: change for by_name in changes.values() for name, change in by_name.items()}:
        listed = "; ".join(f"{name} gives {now} now and {then} then" for name, (now, then) in sorted(named.items()))
        warn_deprecated("behavior.inflect-singular-names", details=f"Item names that change: {listed}.")
