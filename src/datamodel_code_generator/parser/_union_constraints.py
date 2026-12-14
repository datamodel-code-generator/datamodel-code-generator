"""Omit the keywords beside a union that a member cannot take, when no check is lost (``--field-constraints``, #6022).

The keywords a schema declares beside ``anyOf`` or ``oneOf`` are written on the field that holds the union
(``root: R1 | R2 = Field(..., min_length=2)``; ``parser/_value_keywords.py:union_sibling_constraints`` records them).
An output model that writes constraints as ``Field()`` arguments has Pydantic apply them to the value the union
validates to, so a keyword that a member's value cannot take (``DataTypeManager.member_constraint_keywords``: the
instance of a model, an ``int`` for ``min_length``, the None a type alias or root model of None holds) raises
``TypeError`` for valid values. A member that holds only None counts so only where a None reaches the keyword: none
does when the field writes None around its type, or when the keyword is a type alias's or root model's and every type
that a None comes to writes None around its name (Pydantic checks such a None before the model). A None comes to a
type in an object model's field from the payload, and to one in a type alias or root model when one comes to that
model or no type names it.
The decision leaves an untaken keyword out of the field only when every member keeps the check without it in the
rendered output: the member enforces the keyword itself, as the root model a branch localized it into (``R1`` with
``min_length=2``) or the type alias whose call writes it (``written_constraints``; a ``pattern`` on ``bytes`` counts,
which Pydantic checks from 2.14 on); or the keyword applies to none of its values (an ``int`` for ``min_length``, an
object model); or the member is None; or a member that would lose it is a plain string written in place with it.
Otherwise the field stays as it is. A keyword the field's call does not write is no candidate, so an output that writes
no ``Field()`` arguments (msgspec, which leaves out what a union does not take with a warning) keeps its output.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from datamodel_code_generator._container_kinds import CONTAINERS
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._model_keys import model_key_of
from datamodel_code_generator.model._field_imports import field_admits_none
from datamodel_code_generator.parser._phases import DecisionPass, live_model_of

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser._phases import FinalFacts, _DecisionWriter
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

__all__ = ["OMIT_UNTAKEN_UNION_CONSTRAINTS"]


def _keeps_check(  # noqa: PLR0917
    facts: FinalFacts,
    model_of: Callable[[Reference], DataModel | None],
    data_type: DataType,
    keyword: str,
    value: object,
    seen: frozenset[int] = frozenset(),
) -> bool:
    """Return whether every value of ``data_type`` meets ``keyword`` at ``value`` when the field leaves it out.

    None does. A union does when every member does. A type alias or a root model does when the call of its field
    writes the keyword at that value (``written_constraints``), or when its type does. An enum, and a type that names
    no model, does when its values are of a kind whose keywords it takes and the keyword is not one of them. An object
    model does, as no such keyword applies to an object. A model the facts do not hold, or one its own type names
    again, does not.
    """
    if (reference := data_type.reference) is None:
        if data_type.data_types and data_type not in CONTAINERS:
            return all(_keeps_check(facts, model_of, member, keyword, value, seen) for member in data_type.data_types)
        keywords = facts.member_keywords(data_type, model_of)
        return keywords is None or (bool(keywords) and keyword not in keywords)
    if (model := None if id(reference) in seen else model_of(reference)) is None:
        return False
    match model.form:
        case "alias" | "root":
            fields = model.fields
            return bool(fields) and (
                fields[0].written_constraints.get(keyword) == value
                or _keeps_check(facts, model_of, fields[0].data_type, keyword, value, seen | {id(reference)})
            )
        case "enum":
            keywords = facts.member_keywords(data_type, model_of)
            return bool(keywords) and keyword not in keywords
    return True


def _members_constrained_in_place(
    facts: FinalFacts,
    model_of: Callable[[Reference], DataModel | None],
    data_type: DataType,
    untaken: Mapping[str, object],
) -> list[tuple[DataType, object]] | None:
    """Return each member of ``data_type`` that loses a check of ``untaken`` with the type that holds it in place.

    A member keeps a check as ``_keeps_check`` says; one that loses some is written with them where it is a plain
    string (``FinalFacts.constrained_member``). None when a member that loses a check is anything else.
    """
    planned: list[tuple[DataType, object]] = []
    pending = [data_type]
    while pending:
        current = pending.pop()
        if current.data_types and current not in CONTAINERS:
            pending.extend(reversed(current.data_types))
            continue
        if not (
            lost := {
                key: value for key, value in untaken.items() if not _keeps_check(facts, model_of, current, key, value)
            }
        ):
            continue
        if (written := facts.constrained_member(current, lost)) is None:
            return None
        planned.append((current, written))
    return planned


def _models_none_never_reaches(facts: FinalFacts) -> frozenset[ModelKey]:
    """Return the live models that types of live models name, to none of which a None of a payload comes.

    A type passes None on to the model it names unless None is written around the name before the nearest container:
    on the type itself, on a union that holds it, or by the field around its whole type (``field_admits_none``);
    Pydantic checks that None first (its nullable schema). A None comes to the type from the payload in the field of an
    object model, and in a type alias or root model only when one comes to that model: one no type names, or one a
    type passes None on to.
    """
    named: set[ModelKey] = set()
    reached: set[ModelKey] = set()
    passes: dict[ModelKey, set[ModelKey]] = {}
    for model in facts.live_models:
        holder = model_key_of(model.reference) if model.form in {"alias", "root"} else None
        for field in model.fields:
            pending = [(field.data_type, field_admits_none(field))]
            while pending:
                node, outside = pending.pop()
                outside = outside or node.admits_none
                if (reference := node.reference) is not None:
                    named.add(key := model_key_of(reference))
                    if not outside:
                        (reached if holder is None else passes.setdefault(holder, set())).add(key)
                inside = outside and node not in CONTAINERS
                pending.extend((child, inside) for child in type_children(node))
    pending_keys = [*reached, *(key for key in passes if key not in named)]
    reached.update(pending_keys)
    while pending_keys:
        for key in passes.get(pending_keys.pop(), ()):
            if key not in reached:
                reached.add(key)
                pending_keys.append(key)
    return frozenset(named - reached)


def _holds_only_none(facts: FinalFacts, model_of: Callable[[Reference], DataModel | None], data_type: DataType) -> bool:
    """Return whether ``data_type`` names a type alias or a root model whose type holds only None."""
    return (
        (reference := data_type.reference) is not None
        and (model := model_of(reference)) is not None
        and model.form in {"alias", "root"}
        and bool(model.fields)
        and facts.member_keywords(model.fields[0].data_type, model_of) is None
    )


def _none_never_reaches(model: DataModel, field: DataModelFieldBase, unreached: frozenset[ModelKey]) -> bool:
    """Return whether no None reaches the keywords of ``field``.

    None does not when the field writes None around its type, or when every type that names the type alias or root
    model holding it writes None around the name.
    """
    return field_admits_none(field) or (model.form in {"alias", "root"} and model_key_of(model.reference) in unreached)


def _omit_untaken_union_constraints(facts: FinalFacts, writer: _DecisionWriter) -> None:
    """Leave out of each field the keywords beside a union that its type does not take, when no check is lost.

    The keywords are those the call of the field writes (``written_constraints``) at the value the union declares them
    with. They all go when every member keeps each check without the field, or a member that would lose one is a plain
    string written in place, which then holds the keywords it loses (``O | constr(max_length=3)``, #6053); otherwise
    the field keeps them all, and its output stays as it was.
    """
    model_of = live_model_of(facts)
    unreached: frozenset[ModelKey] | None = None
    for model in facts.live_models:
        for field in model.fields:
            if not (siblings := field.union_sibling_constraints):
                continue
            taken = facts.member_keywords(field.data_type, model_of) or frozenset()
            written = field.written_constraints
            untaken = {key: value for key, value in siblings.items() if key not in taken and written.get(key) == value}
            if (
                untaken
                and (
                    none_members := {id(m) for m in field.data_type.data_types if _holds_only_none(facts, model_of, m)}
                )
                and _none_never_reaches(
                    model, field, unreached := _models_none_never_reaches(facts) if unreached is None else unreached
                )
            ):
                values = [
                    keywords
                    for member in field.data_type.data_types
                    if id(member) not in none_members
                    and (keywords := facts.member_keywords(member, model_of)) is not None
                ]
                untaken = {key: value for key, value in untaken.items() if any(key not in kw for kw in values)}
            if (
                untaken
                and (members := _members_constrained_in_place(facts, model_of, field.data_type, untaken)) is not None
            ):
                writer.drop_field_constraints(model, field, frozenset(untaken), members)


OMIT_UNTAKEN_UNION_CONSTRAINTS = DecisionPass(
    {
        "name": "omit_untaken_union_constraints",
        "issue": "#6022",
    },
    _omit_untaken_union_constraints,
    when=lambda parser: parser.field_constraints,
)
