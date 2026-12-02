"""Target-independent matching for rendered Python decorators."""

from __future__ import annotations

import keyword
import token
import tokenize
from functools import lru_cache
from io import StringIO
from typing import TYPE_CHECKING, Final, cast

from datamodel_code_generator._target_unicode import is_python_name, lent_text
from datamodel_code_generator.python_literal import message_repr

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

_OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSE_TOKENS = frozenset(_OPEN_TO_CLOSE.values())
_INVALID_TOKEN_TYPES = frozenset({token.INDENT, token.DEDENT, token.ERRORTOKEN})
_COMPONENT_EMPTY = 0
_COMPONENT_HAS_CONTENT = 1
_COMPONENT_AFTER_COMMA = 2
_COMPONENT_AFTER_EQUALS = 3
_PATH_SKIPPED_TOKEN_TYPES = frozenset({token.COMMENT, token.ENDMARKER})
_LINE_BREAK_TOKEN_TYPES = frozenset({token.NEWLINE, tokenize.NL})
_PATH_END_BRACKETS = frozenset("()[]")
_OPENER_CLOSERS: Final = {(token.OP, opener): closer for opener, closer in _OPEN_TO_CLOSE.items()}
_CLOSER_TOKENS: Final = frozenset((token.OP, closer) for closer in _CLOSE_TOKENS)
_OPEN_QUOTE_TOKENS: Final = frozenset((token.ERRORTOKEN, quote) for quote in "'\"")
"""The quote of a string that its line does not end, as Python 3.11's tokenizer reads it; later ones raise instead."""


def _is_parenthesized_name(body: str, name: str) -> bool:
    """Match a name wrapped only in parentheses without invoking the tokenizer."""
    index = 0
    depth = 0
    body_length = len(body)

    while index < body_length:
        while index < body_length and body[index].isspace():
            index += 1
        if index >= body_length or body[index] != "(":
            break
        depth += 1
        index += 1

    if not depth or not body.startswith(name, index):
        return False
    index += len(name)

    while depth:
        while index < body_length and body[index].isspace():
            index += 1
        if index >= body_length or body[index] != ")":
            return False
        depth -= 1
        index += 1

    return not body[index:].strip()


def _token_types(*names: str) -> frozenset[int]:
    """Return the token types of the running tokenizer that ``names`` name; a name it does not have names none."""
    return frozenset(token_type for token_type, name in token.tok_name.items() if name in names)


_F_STRING_BOUNDS: Final = (_token_types("FSTRING_START"), _token_types("FSTRING_END"))
_OPAQUE_STRING_BOUNDS: Final = (
    _token_types("FSTRING_START", "TSTRING_START"),
    _token_types("FSTRING_END", "TSTRING_END"),
)


def string_token_spans(
    source: str, *, template_strings: bool = True
) -> Iterator[tuple[tokenize.TokenInfo, tokenize.TokenInfo]]:
    """Yield each token of ``source`` as its first and last token: a string expression is one, from START to END.

    Its interior stays unread: the running tokenizer is no parser for the target's syntax.
    """
    starts, ends = _OPAQUE_STRING_BOUNDS if template_strings else _F_STRING_BOUNDS
    depth = 0
    first: tokenize.TokenInfo | None = None
    for item in tokenize.generate_tokens(StringIO(source).readline):
        if item.type in starts:
            if not depth:
                first = item
            depth += 1
        elif not depth:
            yield item, item
        elif item.type in ends and not (depth := depth - 1):
            yield cast("tokenize.TokenInfo", first), item


def _significant_tokens(source: str) -> tuple[tokenize.TokenInfo, ...] | None:
    """Tokenize one logical outer decorator shape with balanced brackets."""
    result: list[tokenize.TokenInfo] = []
    brackets: list[str] = []
    logical_line_ended = False

    try:
        token_iterator = (first for first, _ in string_token_spans(source))
        while (item := next(token_iterator)).type != token.ENDMARKER:
            if logical_line_ended or item.type in _INVALID_TOKEN_TYPES:
                return None
            if item.type == token.NEWLINE:
                logical_line_ended = True
                continue
            if item.type == tokenize.NL:
                continue
            if item.type == token.COMMENT:
                if not brackets and not result:
                    return None
                continue

            result.append(item)
            if item.type != token.OP:
                continue
            if closing := _OPEN_TO_CLOSE.get(item.string):
                brackets.append(closing)
            elif item.string in _CLOSE_TOKENS and (not brackets or item.string != brackets.pop()):
                return None
    except (SyntaxError, tokenize.TokenError, UnicodeError):
        return None
    return tuple(result)


def _consume_group(tokens: tuple[tokenize.TokenInfo, ...], index: int) -> int | None:
    """Return the index after one balanced group with valid separators."""
    # Each frame stores the state of the current comma-delimited component:
    # 0 is empty, 1 has content, 2 follows a comma, and 3 follows '='. Bracket
    # pairing was already validated while tokenizing.
    stack = [_COMPONENT_EMPTY]
    token_index = index + 1
    while stack:
        current = tokens[token_index]
        if current.type != token.OP:
            stack[-1] = _COMPONENT_HAS_CONTENT
        else:
            value = current.string
            if value in _OPEN_TO_CLOSE:
                stack[-1] = _COMPONENT_HAS_CONTENT
                stack.append(_COMPONENT_EMPTY)
            elif value in _CLOSE_TOKENS:
                if stack.pop() == _COMPONENT_AFTER_EQUALS:
                    return None
            elif value == ",":
                if stack[-1] != _COMPONENT_HAS_CONTENT:
                    return None
                stack[-1] = _COMPONENT_AFTER_COMMA
            elif value == "=":
                if stack[-1] != _COMPONENT_HAS_CONTENT:
                    return None
                stack[-1] = _COMPONENT_AFTER_EQUALS
            elif value == ";":
                return None
            else:
                stack[-1] = _COMPONENT_HAS_CONTENT
        token_index += 1
    return token_index


def _parse_direct_target(
    tokens: tuple[tokenize.TokenInfo, ...],
    index: int,
) -> tuple[str, int, bool] | None:
    """Parse a possibly parenthesized name with at most one direct call."""
    wrapper_depth = 0
    while index < len(tokens) and tokens[index].string == "(":
        wrapper_depth += 1
        index += 1
    if index >= len(tokens) or tokens[index].type != token.NAME or keyword.iskeyword(name := tokens[index].string):
        return None
    index += 1
    has_call = False

    while index < len(tokens):
        if wrapper_depth and tokens[index].string == ")":
            wrapper_depth -= 1
            index += 1
        elif not has_call and tokens[index].string == "(":
            if (group_end := _consume_group(tokens, index)) is None:
                return None
            index = group_end
            has_call = True
        else:
            break
    return None if wrapper_depth else (name, index, has_call)


def _host_source(text: str) -> tuple[str, Callable[[str], str]]:
    """Return text the running tokenizer reads as every Python version does, and the restorer of a text read from it.

    A character UTF-8 cannot encode is its backslash escape, and an identifier character of a target that the running
    interpreter does not know a letter it knows (``lent_text``).
    """
    return lent_text(text.encode(errors="backslashreplace").decode())


def _goes_on(part: str) -> bool:
    """Return whether Python's tokenizer reads ``part`` as going on after its end, inside a bracket or a string.

    The part is read inside parentheses, where line breaks, indentation and a backslash at a line end go on as inside a
    decorator's brackets and a comment ends at its line end. It goes on when the tokenizer stops inside a bracket or a
    string of any quoting (Python 3.11 reads the quote of a string that its line does not end as an error token
    instead), and when a closing bracket does not close the innermost open one, which no later text mends.
    """
    closers: list[str] = []
    try:
        for item, _ in string_token_spans(f"({_host_source(part)[0]}\n)"):
            if closer := _OPENER_CLOSERS.get(key := (item.type, item.string)):
                closers.append(closer)
            elif key in _OPEN_QUOTE_TOKENS or (key in _CLOSER_TOKENS and (not closers or closers.pop() != item.string)):
                return True
    except (SyntaxError, tokenize.TokenError):
        return True
    return bool(closers)


def python_source_items(text: str) -> list[str]:
    """Return the Python expressions of a comma-delimited text as Python reads them, stripped, without empty ones.

    The text is cut at each comma, and a part is joined with the next while Python's tokenizer reads it as going on
    (``_goes_on``): a comma inside the brackets or a string of an expression is part of it, as in
    ``@deprecated('old, use New')``. A ``#`` outside brackets starts a comment up to the next comma, as each part is
    read alone; inside brackets, up to the line end. Raise ValueError for a text left going on at its end.
    """
    items: list[str] = []
    pending: str | None = None
    for part in text.split(","):
        pending = part if pending is None else f"{pending},{part}"
        if not _goes_on(pending):
            items.append(pending)
            pending = None
    if pending is not None:
        msg = f"{message_repr(pending.strip())} has a bracket or quote without its pair"
        raise ValueError(msg)
    return [stripped for item in items if (stripped := item.strip())]


def python_decorator_path(decorator: str) -> str:
    """Return the path a decorator names: its tokens after ``@`` and opening parentheses, up to its next bracket.

    The tokens after the bracket, such as the arguments of a call, are not read. Comments, line breaks inside the
    opening parentheses and the whitespace around a dot are no part of the path; other whitespace between two tokens
    is kept as one space, so ``a.b if c else d`` names no path. A line break outside the parentheses ends the
    decorator's line; a decorator whose text the tokenizer cannot read before that bracket, or that goes on after that
    line, names itself as a whole, ``@`` included, so no path reads it. A character UTF-8 cannot encode is read as its
    backslash escape, as every Python version reads it the same way, and an identifier character of a target that the
    running interpreter does not know is read as a letter it knows (``host_identifiers``) and given back in the path.
    """
    source, restore = _host_source(decorator.removeprefix("@").lstrip(" \t\f"))
    path: list[str] = []
    previous: tokenize.TokenInfo | None = None
    depth = 0
    line_ended = False
    try:
        for item in tokenize.generate_tokens(StringIO(source).readline):
            if item.type in _LINE_BREAK_TOKEN_TYPES:
                line_ended = line_ended or not depth
                continue
            if item.type in _PATH_SKIPPED_TOKEN_TYPES:
                continue
            if line_ended or item.type in _INVALID_TOKEN_TYPES:
                return decorator
            if previous is None and item.string == "(":
                depth += 1
                continue
            if item.type == token.OP and item.string in _PATH_END_BRACKETS:
                break
            if previous is not None and previous.end != item.start and "." not in {previous.string, item.string}:
                path.append(" ")
            path.append(item.string)
            previous = item
    except (SyntaxError, tokenize.TokenError):
        return decorator
    return restore("".join(path))


@lru_cache(maxsize=128)
def is_named_python_decorator(decorator: str, name: str) -> bool:
    """Match an exact unqualified target without parsing target expressions.

    The names are read by the target's identifier characters, whatever interpreter runs: a character the running
    interpreter does not know is read as a letter it knows (``host_identifiers``) and given back before it is matched.
    """
    if decorator[:1] != "@" or not is_python_name(name):
        return False

    body = decorator[1:].strip()
    source, restore = lent_text(body)
    if source.isidentifier():
        return body == name
    if _is_parenthesized_name(body, name):
        return True
    if not body or (tokens := _significant_tokens(source)) is None:
        return False
    return (
        (parsed := _parse_direct_target(tokens, 0)) is not None
        and parsed[1] == len(tokens)
        and restore(parsed[0]) == name
    )
