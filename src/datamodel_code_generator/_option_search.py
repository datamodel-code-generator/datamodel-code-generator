"""How an option of the command line is found and described: the rows and the JSON items of ``--search-options``.

This module joins the four homes of an option, each of which stays the home of its own facts and is only read here:
the option table and the argparse action built from its row, the documentation row (``CLI_OPTION_META``) with its
relations, the dated preset groups and the recommender's registry. It also holds the one rule that a field the dated
standard presets set in every context needs no registry entry (``preset_decided_fields``).

Only the command and the scripts that print an option import it, as it loads the presets and the recommender's rules;
the JSON payload of its items is a command output payload of ``_structured_output``.
"""

from __future__ import annotations

import textwrap
from functools import cache
from typing import TYPE_CHECKING

from datamodel_code_generator._option_names import option_flag
from datamodel_code_generator._option_table import OPTIONS
from datamodel_code_generator._recommend._rules import NotRecommendedOption, load_rules
from datamodel_code_generator._requirements import REQUIREMENTS
from datamodel_code_generator._structured_output import (
    OptionRelationItem,
    OptionSearchItem,
    PresetGroupItem,
    PresetParticipation,
    RecommenderDecision,
)
from datamodel_code_generator.cli_options import CLI_OPTION_META, OPTION_RELATION_KINDS, _option_actions
from datamodel_code_generator.preset import _preset_date, get_preset_infos
from datamodel_code_generator.prompt import _option_metadata, _serialize_value

if TYPE_CHECKING:
    from argparse import Action, ArgumentParser
    from collections.abc import Iterable

    from datamodel_code_generator.preset import PresetOptionGroup

WIDTH = 88
"""The width the help of a row is wrapped at, never the terminal's, so that the text is the same everywhere."""
INDENT = "  "
NO_MATCH = 'No option matches "{query}".'


def option_records(parser: ArgumentParser) -> list[OptionSearchItem]:
    """Return one item for each option of the parser, in the order its help lists them."""
    return [_record(action) for action in _option_actions(parser)]


def _record(action: Action) -> OptionSearchItem:
    """Return the item of an argparse action, its documentation read by flag, as only a --no- form may have a row."""
    flags = action.option_strings
    metas = [(flag, meta) for flag in flags if (meta := CLI_OPTION_META.get(flag)) is not None]
    row = next(option for option in OPTIONS if not set(option.flags).isdisjoint(flags))
    return OptionSearchItem(
        **dict(_option_metadata(action)),
        group=next((meta.group.value for _, meta in metas if meta.group is not None), None),
        pyproject_key=option_flag(row.dest).removeprefix("--") if row.config else None,
        relations=[
            OptionRelationItem(
                flag=flag,
                kind=kind,
                option=relation.option,
                value=_serialize_value(relation.value),
                when=_serialize_value(relation.when),
                message=relation.message,
            )
            for flag, meta in metas
            for kind in OPTION_RELATION_KINDS
            for relation in getattr(meta, kind)
        ],
        presets=preset_participation(action.dest),
        recommender=recommender_decision(action.dest),
    )


def preset_participation(dest: str) -> list[PresetParticipation]:
    """Return, for each kind of dated preset that sets the field in any of its dates, where it starts and ends now."""
    return list(_participations().get(dest, ()))


@cache
def _participations() -> dict[str, tuple[PresetParticipation, ...]]:
    """Return the preset participation of every field the dated presets set, by field, in one pass over the presets.

    The groups of the newest date are those of every preset of that kind and date, the Python versions together, each
    group once, in the order the presets first give them.
    """
    first: dict[tuple[str, str], str] = {}
    newest: dict[str, str] = {}
    groups: dict[tuple[str, str, str], list[PresetOptionGroup]] = {}
    for info in get_preset_infos():
        kind = info.name.value.partition("-")[0]
        date = _preset_date(info)
        newest[kind] = max(newest.get(kind, date), date)
        for group in info.option_groups:
            for item in group.config.items():
                key = (item.field_name, kind)
                first[key] = min(first.get(key, date), date)
                if group not in (dated := groups.setdefault((*key, date), [])):
                    dated.append(group)
    participations: dict[str, list[PresetParticipation]] = {}
    for (field, kind), since in first.items():
        participations.setdefault(field, []).append(
            PresetParticipation(
                kind=kind,
                first=since,
                newest=newest[kind],
                groups=[_group_item(group, field) for group in groups.get((field, kind, newest[kind]), ())],
            )
        )
    return {field: tuple(items) for field, items in participations.items()}


def _group_item(group: PresetOptionGroup, field: str) -> PresetGroupItem:
    """Return a preset group as the item of a field it sets, the value as pyproject.toml spells it."""
    return PresetGroupItem(
        title=group.title,
        value=next(item.pyproject_value for item in group.config.items() if item.field_name == field),
        output_model_types=sorted(kind.value for kind in group.output_model_types),
        input_file_types=sorted(kind.value for kind in group.input_file_types),
        python_strenum=group.requires_python_strenum,
    )


@cache
def preset_decided_fields() -> frozenset[str]:
    """Return the config fields a dated standard preset sets in every context; they need no registry entry.

    The recommendation starts from a dated preset, so the preset decides such a field.
    """
    return frozenset(
        item.field_name
        for info in get_preset_infos()
        if info.name.value.startswith("standard-")
        for group in info.option_groups
        if not (group.input_file_types or group.output_model_types or group.requires_python_strenum)
        for item in group.config.items()
    )


def recommender_decision(dest: str) -> RecommenderDecision:
    """Return what the recommender's registry says of a field; one without an entry is decided by the presets.

    ``test_every_option_is_registered_with_the_recommender`` fails for a field that has no entry and that the presets
    do not decide (``preset_decided_fields``).
    """
    entry = load_rules().data.options.get(dest)
    if entry is None:
        return RecommenderDecision(decision="preset", rules=[], category=None, reason=None)
    if isinstance(entry, NotRecommendedOption):
        return RecommenderDecision(
            decision="not-set-by-rules", rules=[], category=entry.not_recommended, reason=entry.reason
        )
    return RecommenderDecision(decision="rules", rules=list(entry.rules), category=None, reason=None)


def _normal(text: str) -> str:
    """Return text as the search compares it: casefolded, with ``_`` read as ``-``."""
    return text.strip().casefold().replace("_", "-")


def search_options(query: str, records: Iterable[OptionSearchItem]) -> list[OptionSearchItem]:
    """Return the records the query finds, in their order.

    One word that starts with ``-`` is a flag and finds only the record of that flag. Another word that is the name of
    an option or a config field finds those records; any other query finds the records whose flags, config field,
    category, group, help and choices hold every word, leading dashes left out.
    """
    records = list(records)
    normal = _normal(query)
    words = normal.split()
    if len(words) == 1 and normal.startswith("-"):
        return [record for record in records if normal in map(_normal, record.flags)]
    if len(words) == 1 and (
        named := [record for record in records if f"--{normal}" in record.flags or _normal(record.dest) == normal]
    ):
        return named
    terms = [word.lstrip("-") for word in words]
    return [record for record in records if all(term in _searched_text(record) for term in terms)]


def _searched_text(record: OptionSearchItem) -> str:
    """Return the text of a record that words are searched in."""
    choices = [str(choice) for choice in record.choices or ()]
    return _normal(
        " ".join([*record.flags, record.dest, record.category, record.group or "", record.description, *choices])
    )


def render_option_search(query: str, rows: list[OptionSearchItem]) -> str:
    """Return the text of the rows the query finds, one block per row, or the line that says none matches."""
    if not rows:
        return NO_MATCH.format(query=query)
    return "\n\n".join("\n".join(_row_lines(row)) for row in rows)


def _row_lines(row: OptionSearchItem) -> list[str]:
    """Return the lines of a row: its flags, then indented what it is, sets, relates to and how it is decided."""
    lines = [
        ", ".join(row.flags),
        f"{INDENT}category: {row.category}",
        *textwrap.wrap(
            row.description,
            WIDTH,
            initial_indent=INDENT,
            subsequent_indent=INDENT,
            break_long_words=False,
            break_on_hyphens=False,
        ),
    ]
    if row.choices:
        lines.append(f"{INDENT}choices: {', '.join(_text(choice) for choice in row.choices)}")
    if row.pyproject_key is not None:
        lines.append(f"{INDENT}pyproject.toml: {row.pyproject_key}")
    lines += [f"{INDENT}{_relation_text(row, relation)}" for relation in row.relations]
    return [*lines, *(f"{INDENT}{line}" for line in label_lines(row))]


def _relation_text(row: OptionSearchItem, relation: OptionRelationItem) -> str:
    value = "" if relation.value is None else f"={_text(relation.value)}"
    source = "" if relation.flag == row.name else f" (from {relation.flag})"
    return f"{relation.kind} {relation.option}{value}{source}"


def label_lines(item: OptionSearchItem) -> list[str]:
    """Return the lines that say which dated presets set an option and what the recommender's registry says of it."""
    lines = [
        f"preset {participation.kind}: since {participation.first}; {participation.newest} sets "
        + ("; ".join(map(_group_text, participation.groups)) or "nothing")
        for participation in item.presets
    ]
    return [*lines, f"recommender: {_decision_text(item.recommender)}"]


def _group_text(group: PresetGroupItem) -> str:
    """Return the value a preset group gives and the outputs it gives it for, none for every output."""
    strenum = [f"Python {REQUIREMENTS['python.strenum'].minimum}+"] if group.python_strenum else []
    scope = [*group.output_model_types, *(f"{kind} input" for kind in group.input_file_types), *strenum]
    return f"{_text(group.value)} for {', '.join(scope)}" if scope else _text(group.value)


def _decision_text(decision: RecommenderDecision) -> str:
    if decision.decision == "rules":
        return f"set by rules {', '.join(decision.rules)} when the schema matches"
    if decision.decision == "not-set-by-rules":
        return f"not set by its rules ({decision.category}): {decision.reason}"
    return "no registry entry; the dated preset it starts from decides it"


def _text(value: object) -> str:
    """Return a JSON value as the text spells it: a list as its items in brackets, anything else as ``str`` does."""
    if isinstance(value, list):
        return f"[{', '.join(map(_text, value))}]"
    return str(value)
