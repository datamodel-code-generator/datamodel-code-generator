"""Write the bool members of a union before its float members (``--order-bool-before-float-union-members``, #7657).

The union serializer of Pydantic before 2.9 takes the first member whose serializer accepts a value, and a float's
accepts a bool, which it writes as ``1.0``; so a model with a ``float | bool`` field dumps ``True`` as ``1.0``. The
decision writes every bool member that follows the first float member of a union just before it, in its order, and
leaves every other member in its place (``union_assembly.bool_before_float``): ``float | str | bool`` becomes
``bool | float | str``. The members are those the union is written with, a union of its own among them spread when it
only groups its members (``types._groups_members``); a nested union that writes something of its own (a
discriminator, an annotation, a ``x-python-type``) is one member of neither kind. A moved bool leaves the nested union
that holds it, which keeps its own None, and goes into the union that holds the first float member.

A float member is ``float``, a Pydantic float type (``StrictFloat``, ``confloat(...)``, ``PositiveFloat``, ...) or a
``x-python-type`` of ``float``; a bool member ``bool``, ``StrictBool`` or a ``x-python-type`` of ``bool``. A member
that names a type alias counts as the alias's value, without the None it admits: an alias of a union of several other
members is neither. A root model, a container, a ``Literal``, an Enum and an object model are neither.

Pydantic tries the members of a union under ``--union-mode left_to_right`` in the order they are written, where a bool
member before a float one would read the numbers 0 and 1 as booleans, so the decision does not run under that mode
even with the option, and leaves alone the own union of a field whose ``union_mode`` is ``left_to_right``, a schema
keyword kept with ``--field-extra-keys`` (``JsonSchemaParser.get_field_extras``); a union inside a container of that
field is validated in smart mode and is ordered.
Every write goes to a copy of the field's type tree (``_DecisionWriter.order_union_members``), so the nodes other
fields share keep their order; the generated client and server read the order from the models they name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from datamodel_code_generator._container_kinds import CONTAINERS
from datamodel_code_generator.enums import UnionMode
from datamodel_code_generator.model._decisions.union_assembly import bool_before_float, named_order_kind
from datamodel_code_generator.parser._passes._shared import (
    rewrite_written_members,
    union_root_members,
    union_roots,
)
from datamodel_code_generator.parser._phases import DecisionPass, live_model_of
from datamodel_code_generator.types import _groups_members, _union_members, _written_member

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from datamodel_code_generator._python_type_binding import BoundPythonType
    from datamodel_code_generator.model._decisions.union_assembly import OrderKind
    from datamodel_code_generator.model.base import DataModel
    from datamodel_code_generator.parser._passes._shared import MemberRewrite, RewrittenMember
    from datamodel_code_generator.parser._phases import FinalFacts, _DecisionWriter
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

__all__ = ["ORDER_BOOL_BEFORE_FLOAT_UNION_MEMBERS"]

_NONE: Final = "None"


def _written(members: Iterable[DataType]) -> Iterator[DataType]:
    """Yield the members a union is written with, spreading each member that is a union only grouping its members."""
    for member in members:
        if _union_members(member) and _groups_members(member):
            yield from _written(member.data_types)
        else:
            yield member


def _python_type_kind(bound: BoundPythonType) -> OrderKind | None:
    """Return whether a ``x-python-type`` writes ``float`` or ``bool``, builtins spellings included."""
    return None if (name := bound.builtin_name()) is None else named_order_kind(None, name)


def _named_kind(member: DataType) -> OrderKind | Reference | None:
    """Return whether ``member`` is a float or a bool member by what it writes, or the reference of a model it names.

    A type that only wraps one member is that member (``_written_member``); a member that names no type, such as a
    union that writes something of its own, is neither.
    """
    member = _written_member(member)
    if (reference := member.reference) is not None:
        return reference
    if member in CONTAINERS or member.literals or member.enum_member_literals:
        return None
    if (bound := member.python_type) is not None:
        return _python_type_kind(bound)
    if (import_ := member.import_) is not None:
        return named_order_kind(import_.from_, import_.import_)
    return None if member.type is None else named_order_kind(None, member.type)


def _wrapped_none(member: DataType) -> bool:
    """Return whether ``member`` admits None through a type that wraps the member it is written as, not through it."""
    return member.admits_none and not _written_member(member).admits_none


def _may_move(named: list[OrderKind | Reference | None]) -> bool:
    """Return whether a bool member may follow a float member, a member naming a model counting as either."""
    floats = False
    for kind in named:
        either = kind is not None and not isinstance(kind, str)
        if floats and (either or kind == "bool"):
            return True
        floats = floats or either or kind == "float"
    return False


class _Kinds:
    """What each union member is to the order, following the type aliases it names in the live models."""

    __slots__ = ("_facts", "_model_of")

    def __init__(self, facts: FinalFacts) -> None:
        self._facts = facts
        self._model_of: Callable[[Reference], DataModel | None] | None = None

    def _model(self, reference: Reference) -> DataModel | None:
        """Return the live model ``reference`` names; the lookup is built on the first reference a union reads."""
        if (model_of := self._model_of) is None:
            model_of = self._model_of = live_model_of(self._facts)
        return model_of(reference)

    def of(self, member: DataType, seen: frozenset[int] = frozenset()) -> OrderKind | None:
        """Return whether ``member`` is a float or a bool member, or None when it is neither (``_named_kind``)."""
        kind = _named_kind(member)
        return kind if kind is None or isinstance(kind, str) else self._alias_kind(kind, seen)

    def _alias_kind(self, reference: Reference, seen: frozenset[int]) -> OrderKind | None:
        """Return the kind of the value of the type alias ``reference`` names; a model of another form is neither.

        The value counts without the None it admits; a fieldless alias counts as the alias it reuses.
        """
        if id(reference) in seen or (model := self._model(reference)) is None or model.form != "alias":
            return None
        seen |= {id(reference)}
        if not model.fields:
            return next((self.of(base, seen) for base in model.base_classes), None)
        value = model.fields[0].data_type
        members = [member for member in _written(union_root_members(value) or (value,)) if member.type != _NONE]
        return self.of(members[0], seen) if len(members) == 1 else None

    def rewrites(self, union: DataType) -> list[MemberRewrite]:
        """Return the member lists that write ``union`` with its bool members before its float ones, or nothing."""
        members = list(_written(union_root_members(union)))
        named = [_named_kind(member) for member in members]
        if not _may_move(named):
            return []
        kinds = [
            kind if kind is None or isinstance(kind, str) else self._alias_kind(kind, frozenset()) for kind in named
        ]
        if (order := bool_before_float(kinds)) is None:
            return []
        before, moved = order
        removed = {id(members[index]) for index in moved}
        held = next((id(members[index]) for index in moved if _wrapped_none(members[index])), None)
        if any(member.admits_none for member in members if id(member) not in removed):
            held = None

        def left(member: DataType) -> tuple[RewrittenMember, ...]:
            return (_NONE,) if id(member) == held else ()

        return rewrite_written_members(
            union, removed, members[before], [_written_member(members[index]) for index in moved], left
        )


def _order_bool_before_float_union_members(facts: FinalFacts, writer: _DecisionWriter) -> None:
    """Write the bool members of every union of a live model before its float members.

    Every type is planned before the first write: the fields of each live model (the value of a type alias or root
    model is a field) and the types of its additional properties (a TypedDict's ``extra_items``). A field whose own
    ``union_mode`` is ``left_to_right`` (a schema keyword kept as a field extra) keeps the order its own union is
    written in (``_DecisionWriter.keeps_written_order``); a union inside a container of the field is validated in
    smart mode and is ordered.
    """
    kinds = _Kinds(facts)
    fields = [
        (model, field, rewrites)
        for model in facts.live_models
        for field in model.fields
        if (
            rewrites := [
                rewrite
                for union in union_roots(field.data_type)
                if not (union is field.data_type and writer.keeps_written_order(field))
                for rewrite in kinds.rewrites(union)
            ]
        )
    ]
    extras = [
        (model, extra, rewrites)
        for model in facts.live_models
        if (extra := model.additional_properties_type) is not None
        and (rewrites := [rewrite for union in union_roots(extra) for rewrite in kinds.rewrites(union)])
    ]
    for model, field, rewrites in fields:
        writer.order_union_members(model, field, rewrites)
    for model, extra, rewrites in extras:
        writer.order_additional_properties_members(model, extra, rewrites)


ORDER_BOOL_BEFORE_FLOAT_UNION_MEMBERS: Final[DecisionPass] = DecisionPass(
    {"name": "order_bool_before_float_union_members", "issue": "#7657"},
    _order_bool_before_float_union_members,
    when=lambda parser: (
        parser.config.order_bool_before_float_union_members
        and (parser.config.default_field_extras or {}).get("union_mode") is not UnionMode.left_to_right
    ),
)
"""The decision; it runs under ``--order-bool-before-float-union-members``, unless ``--union-mode left_to_right``
validates the members in the order they are written."""
