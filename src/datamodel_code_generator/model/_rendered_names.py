"""The names a model's rendered text loads, and their rewriting through the bindings of its module.

``DataModel._render`` and the module rendering write every bare load of a name the module binds under an alias
alone, a builtin a submodule hides or an import a field name hides, through the alias (``_bind_bare_loads``);
``DataModel.render`` writes a field annotation or default, or a method decorator, that names a name the module binds
beside its alias, a builtin or an import a type alias keeps, which a field name hides, through the alias
(``_bind_field_expressions``;
``FieldNameBindings`` holds both kinds). The pass that aliases the builtins a submodule hides asks which of them a text
loads bare (``_bare_loads_of``), and so does the pass that aliases the module imports named like a builtin, by its own
row. Each parses the rendered text as the target writes it (``host_parsable``, ``_parsed``); the two binders rewrite
name nodes at the offsets the parse gives. A model's own fields are the annotated statements of the class body of its
name (``_class_bodies``), what that body assigns them (``_class_body_assignments``), and the names an expression names
its name nodes (``_names_of``). Nothing here reads a model.
"""

from __future__ import annotations

import ast
from itertools import accumulate
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, TypeAlias, cast

from datamodel_code_generator._target_unicode import host_parsable

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping


def _parsed(rendered: str) -> tuple[ast.Module, Callable[[str], str]]:
    """Return the tree of ``rendered`` at its offsets, as the running interpreter parses it, and how to restore a name.

    Identifier characters the running interpreter does not know are lent letters of the same UTF-8 length and a type
    statement is parsed as an assignment of the same length (`host_parsable`).
    """
    host_source, restore_name = host_parsable(rendered)
    return ast.parse(host_source), restore_name


def _class_bodies(tree: ast.Module, restore_name: Callable[[str], str], class_name: str) -> Iterator[list[ast.stmt]]:
    """Yield the body of each class statement of ``tree`` whose restored name is ``class_name``, in order."""
    return (
        statement.body
        for statement in tree.body
        if isinstance(statement, ast.ClassDef) and restore_name(statement.name) == class_name
    )


_ClassAttributeKind: TypeAlias = Literal["none", "object", "field"]
"""What a class holds under the name of a field once the library has built it (`DataModel._class_attribute_kinds`).

* ``none``: the value ``None``.
* ``object``: any other value, or a descriptor.
* ``field``: the declaration of the field that the library keeps as the attribute (a Pydantic ``FieldInfo``).
"""


def _assigned_kind(value: ast.expr) -> _ClassAttributeKind:
    """Return what a class holds under a name its body assigns ``value`` to, as the text tells it.

    ``none`` for ``None`` and a call whose first argument is ``None`` (``Field(None, ...)``), ``field`` for any other
    call that passes no value default: no first argument but ``...`` and no ``default`` keyword (``Field(...)``,
    ``Field(default_factory=list)``), ``object`` for any other value.
    """
    if not isinstance(value, ast.Call):
        return "none" if isinstance(value, ast.Constant) and value.value is None else "object"
    first = value.args[0] if value.args else None
    if isinstance(first, ast.Constant) and first.value is None:
        return "none"
    if (first is None or (isinstance(first, ast.Constant) and first.value is Ellipsis)) and all(
        keyword.arg != "default" for keyword in value.keywords
    ):
        return "field"
    return "object"


def _class_body_assignments(rendered: str, class_name: str) -> dict[str, _ClassAttributeKind]:
    """Return what the class ``class_name`` of ``rendered`` holds under each name its body assigns with an annotation.

    The kind of the value of each annotated assignment (``_assigned_kind``); none where ``rendered`` has no class of
    that name.
    """
    tree, restore_name = _parsed(rendered)
    return {
        restore_name(node.target.id): _assigned_kind(node.value)
        for node in next(_class_bodies(tree, restore_name, class_name), [])
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None
    }


def _class_body_expressions(statement: ast.stmt) -> tuple[ast.expr, ...]:
    """Return the expressions a class body evaluates for ``statement``.

    A field's annotation and default, a method's decorators.
    """
    match statement:
        case ast.AnnAssign():
            return (statement.annotation,) if statement.value is None else (statement.annotation, statement.value)
        case ast.FunctionDef():
            return tuple(statement.decorator_list)
    return ()


class FieldNameBindings(NamedTuple):
    """The aliases of the names the field names of a module hide, by how far a model writes them.

    ``expressions``: names the module binds beside the alias (a builtin, an import a type alias keeps), written through
    the alias in the field annotations and defaults and the method decorators of a model's class. ``loads``: imports
    the module binds under the alias alone, written through it in every bare load of every model.
    """

    expressions: Mapping[str, str]
    loads: Mapping[str, str]


def _composed_aliases(earlier: Mapping[str, str], later: Mapping[str, str]) -> dict[str, str]:
    """Return the aliases of two passes as the rendered template meets them: each name to its last alias.

    The later pass bound the names the earlier aliases give, as it read texts that write them, so an alias the later
    pass renames is replaced in the earlier entry and the later entry that names it is dropped.
    """
    return {
        **{name: later.get(alias, alias) for name, alias in earlier.items()},
        **{name: alias for name, alias in later.items() if name not in earlier.values()},
    }


def _names_of(tree: ast.AST, *, loads_only: bool = False) -> Iterator[ast.Name]:
    """Yield the name nodes of ``tree`` in ``ast.walk`` order: every one, or only those it loads."""
    return (
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and (not loads_only or isinstance(node.ctx, ast.Load))
    )


def _expression_names(expression: ast.AST, restore_name: Callable[[str], str]) -> set[str]:
    """Return the restored names of every name node of ``expression``, whatever its context."""
    return {restore_name(node.id) for node in _names_of(expression)}


def _rewrite_names(rendered: str, replacements: Iterable[tuple[ast.Name, str]]) -> str:
    """Write each name node parsed from ``rendered`` as its replacement, at the UTF-8 offsets ``ast`` gives."""
    source = rendered.encode()
    offsets = [0, *accumulate(map(len, source.splitlines(keepends=True)))]
    spans = [
        (
            offsets[node.lineno - 1] + node.col_offset,
            offsets[cast("int", node.end_lineno) - 1] + cast("int", node.end_col_offset),
            alias,
        )
        for node, alias in replacements
    ]
    for start, end, alias in sorted(spans, reverse=True):
        source = source[:start] + alias.encode() + source[end:]
    return source.decode()


def _bind_field_expressions(rendered: str, class_name: str, bindings: Mapping[str, str]) -> str:
    """Bind names in field annotations and defaults and in method decorators without changing template objects.

    The rendered text is parsed at its own offsets (`_parsed`), so the name nodes rewrite in place.
    """
    tree, restore_name = _parsed(rendered)
    return _rewrite_names(
        rendered,
        [
            (node, alias)
            for body in _class_bodies(tree, restore_name, class_name)
            for statement in body
            for expression in _class_body_expressions(statement)
            for node in _names_of(expression, loads_only=True)
            if (alias := bindings.get(restore_name(node.id))) is not None
        ],
    )


_NAME_SCOPES: Final = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def _local_names(scope: ast.AST) -> set[str]:
    """Return the names a function, lambda or comprehension binds itself: its parameters and its assigned names."""
    arguments = getattr(scope, "args", None)
    parameters = (
        (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs, arguments.vararg, arguments.kwarg)
        if isinstance(arguments, ast.arguments)
        else ()
    )
    return {parameter.arg for parameter in parameters if parameter is not None} | {
        node.id for node in ast.walk(scope) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }


def _bare_loads(
    tree: ast.AST,
    bound: frozenset[str] = frozenset(),
    is_qualifier: Callable[[str], bool] = frozenset[str]().__contains__,
) -> Iterator[ast.Name]:
    """Yield the names a tree loads bare: loaded, not the module of an attribute (``name.X``), not bound locally.

    The module of an attribute counts for the names ``is_qualifier`` accepts, the imports an alias replaces.
    """
    match tree:
        case ast.Name(ctx=ast.Load()):
            if tree.id not in bound:
                yield tree
        case ast.Attribute(value=ast.Name()):
            if isinstance(base := tree.value, ast.Name) and is_qualifier(base.id) and base.id not in bound:
                yield base
        case _:
            if isinstance(tree, _NAME_SCOPES):
                bound |= _local_names(tree)
            for child in ast.iter_child_nodes(tree):
                yield from _bare_loads(child, bound, is_qualifier)


_BareLoadRule: TypeAlias = Literal["scoped", "legacy-flat-bare-loads"]
"""Which names of a text `_bare_loads_of` counts.

`scoped` the names it loads that no function, lambda or comprehension of it binds itself, the loads
`_bind_bare_loads` rewrites; `legacy-flat-bare-loads` every name node, the stores and the names a function of a
custom template binds included, as the check of module imports named like a builtin counts them since 0.87.0.
"""


def _flat_names(tree: ast.AST) -> Iterator[ast.Name]:
    """Yield every name node of a tree that is not the module of an attribute (``name.X``), whatever its context."""
    attribute_values = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    yield from (node for node in _names_of(tree) if id(node) not in attribute_values)


def _bare_loads_of(rendered: str, names: Collection[str], *, rule: _BareLoadRule = "scoped") -> set[str]:
    """Return the names of ``names`` that ``rendered`` loads bare by the row."""
    tree, restore_name = _parsed(rendered)
    nodes = _bare_loads(tree) if rule == "scoped" else _flat_names(tree)
    return {name for node in nodes if (name := restore_name(node.id)) in names}


def _bind_bare_loads(rendered: str, bindings: Mapping[str, str], qualifiers: Collection[str] = ()) -> str:
    """Write every bare load of a bound name in ``rendered`` through its alias, e.g. ``list_aliased[str]``.

    A name of ``qualifiers`` is written through its alias as the module of an attribute too (``user_aliased.Address``).
    """
    tree, restore_name = _parsed(rendered)
    return _rewrite_names(
        rendered,
        [
            (node, alias)
            for node in _bare_loads(tree, is_qualifier=lambda name: restore_name(name) in qualifiers)
            if (alias := bindings.get(restore_name(node.id))) is not None
        ],
    )
