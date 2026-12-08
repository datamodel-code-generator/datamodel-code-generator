"""Static scan of regex syntax: which patterns every engine runs alike, which need Python's ``re``, and conjunctions.

The scan follows the Rust grammar and never reads the installed pydantic-core or the running Python, so the
decisions made from it do not depend on the environment that generates. Under ``--untrusted-input``
(``PATTERN_SEARCH``) the strings the scan decides are searched with pydantic-core's engine, which finds there what
every engine finds, and no schema pattern runs on Python's ``re``. A leaf: the parser's keyword table
(``parser/_intersection.py``), the literal check (``_constraint_applicability.py``) and the backends read it.
"""

from __future__ import annotations

import math
import re
from contextvars import ContextVar
from functools import cache
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal, TypeAlias, cast

from typing_extensions import TypeIs, final

from datamodel_code_generator._python_syntax import holds_lone_surrogate
from datamodel_code_generator._records import record

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

__all__ = [
    "PATTERN_SEARCH",
    "EngineRow",
    "PatternConjunction",
    "PatternEngine",
    "asks_python_engine",
    "asks_surrogate_engine",
    "conjoin_patterns",
    "control_escapes_keep_meaning",
    "has_lookaround",
    "is_portable_pattern",
    "literal_pattern_value",
    "lookahead_patterns",
    "may_exceed_size_limit",
    "pairwise_patterns",
    "pattern_admits",
    "pattern_engine",
    "pattern_implies",
    "patterns_conjoin_on_every_engine",
    "python_rejects",
    "read_pattern",
    "runs_on_default_engine",
    "scan_regex_syntax",
    "schema_pattern_finds",
    "searches_alike",
    "selects_python_engine",
]

EngineRow: TypeAlias = Literal["model", "adapter"]
"""What selects the ``python-re`` engine of a pattern: the config of a model, or a schema validator's adapter."""
PatternEngine: TypeAlias = Literal["python", "surrogate", "default"]
"""What a pattern asks of the config that builds it (``pattern_engine``): ``python-re`` for its syntax, ``python-re``
for a lone surrogate where the config's other patterns allow it (``selects_python_engine``), or the default engine."""

PATTERN_SEARCH: Final[ContextVar[Callable[[str, str], bool] | None]] = ContextVar("pattern_search", default=None)
"""The search of a schema's pattern in a string under ``--untrusted-input``, which ``Parser.parse`` sets for its run.

It is pydantic-core's default engine, which searches in time linear in the string, so the generator runs no schema
pattern on Python's ``re``, which backtracks: ``pattern_admits`` searches with it and ``schema_pattern_finds`` decides
through ``pattern_admits``. None, as outside such a run, searches with Python's ``re``.
"""

_LOOKAROUND_PATTERN: Final = r"\(\?<?[=!]"
_WHITE_SPACE_CHARACTERS = "\t-\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_UNICODE_WHITE_SPACE = f"[{_WHITE_SPACE_CHARACTERS}]*"
_VERBOSE_SPACE = rf"(?:[{_WHITE_SPACE_CHARACTERS}]|#[^\n]*(?=\n|\Z))*"
_VERBOSE_SPACE_RUN = rf"(?:[{_WHITE_SPACE_CHARACTERS}]|#[^\n]*)+"
_CODE_ESCAPE: Final = r"\\u[0-9A-Fa-f]{4}|\\U[0-9A-Fa-f]{8}|\\[xuU]\{[0-9A-Fa-f]+\}"
_HEXADECIMAL_ESCAPE: Final = rf"{_CODE_ESCAPE}|\\x[0-9A-Fa-f]{{2}}"
_REGEX_ESCAPE_TOKENS = (
    rf"(?P<code>{_CODE_ESCAPE})"
    r"|\\[pPxuUbB]\{[^}]*\}?|\\(?P<escape>.)?|(?P<open>\[\^?\]?)"
)


def _counted_repetition(space: str) -> str:
    """Return the pattern of a counted repetition whose parts may be separated by ``space``, with its two counts."""
    return rf"\{{{space}(?P<lower>[0-9]+){space}(?:,{space}(?:(?P<upper>[0-9]+){space})?)?\}}"


def _regex_token(counted_repetition: str) -> str:
    """Return the token pattern of the scan, which reads a counted repetition as ``counted_repetition`` does."""
    return (
        rf"(?s){_REGEX_ESCAPE_TOKENS}|\(\?P?<(?![=!])[^>()\\]*>|\(\?(?P<group>[>(#]|P=)|\(\?(?P<flags>[A-Za-z-]*)[:)]"
        rf"|(?:{counted_repetition}|[*+?])(?P<possessive>\+)?|(?P<brace>\{{)"
    )


_COUNTED_REPETITION: Final = _counted_repetition(_UNICODE_WHITE_SPACE)
_REGEX_TOKEN: Final = _regex_token(_COUNTED_REPETITION)
_REGEX_CLASS_TOKEN: Final = rf"(?s)\[:\^?[A-Za-z]+:\]|{_REGEX_ESCAPE_TOKENS}|(?P<close>\])"
_REGEX_VERBOSE_TOKEN: Final = rf"{_regex_token(_counted_repetition(_VERBOSE_SPACE))}|(?P<comment>#[^\n]*)"
_REGEX_VERBOSE_CLASS_TOKEN: Final = rf"{_REGEX_CLASS_TOKEN}|(?P<comment>#[^\n]*)"
_VERBOSE_FLAGS: Final = r"\(\?(?P<flags>[A-Za-z]*x[A-Za-z]*(?:-[A-Za-wyz]+)?)\)"
_RUST_REJECTED_ESCAPES = frozenset("0123456789ceghijklmoqyCEFGHIJKLMNOQRTVXYZ")
_RUST_REJECTED_CLASS_ESCAPES = _RUST_REJECTED_ESCAPES | {"b"}
_RUST_REJECTED_FLAGS = frozenset("aL")
_FIRST_SURROGATE = 0xD800
_LAST_SURROGATE = 0xDFFF
_LAST_CODE_POINT = 0x10FFFF
_PY_310 = (3, 10)
_PY_311 = (3, 11)
_PY_314 = (3, 14)


@cache
def _compiled(source: str) -> re.Pattern[str]:
    """Compile one of this module's own patterns on first use, so that importing it costs no compilation."""
    return re.compile(source)


def has_lookaround(pattern: str) -> bool:
    """Return whether a pattern holds a lookahead or lookbehind."""
    return _compiled(_LOOKAROUND_PATTERN).search(pattern) is not None


def _exceeds(lower: str | None, upper: str | None) -> bool:
    """Return whether the digits ``lower`` stand for more than the digits ``upper``, compared as text, not parsed."""
    if lower is None or upper is None:
        return False
    lower, upper = lower.lstrip("0"), upper.lstrip("0")
    return (len(lower), lower) > (len(upper), upper)


def _names_no_scalar_value(code: str | None) -> bool:
    r"""Return whether a hexadecimal escape names a surrogate or a code point past U+10FFFF, which Rust rejects.

    Python's ``re`` reads ``\uD800`` and ``\U0000D800`` as the surrogate they name; no braced escape (``\x{D800}``).
    """
    if code is None:
        return False
    value = int(code[2:].strip("{}"), 16)
    return _FIRST_SURROGATE <= value <= _LAST_SURROGATE or value > _LAST_CODE_POINT


def _rust_rejects_escape(escape: str | None, rejected: frozenset[str]) -> bool:
    """Return whether Rust rejects the character after a backslash: one of ``rejected`` or a non-ASCII one."""
    return escape is not None and (escape in rejected or not escape.isascii())


def _regex_token_requirements(match: re.Match[str]) -> tuple[bool, tuple[int, int]] | None:
    """Return whether a token outside character classes is Rust-rejected and the Python its syntax needs."""
    if (code := match["code"]) is not None:
        return _names_no_scalar_value(code), _PY_310
    if (escape := match["escape"]) is not None:
        return _rust_rejects_escape(escape, _RUST_REJECTED_ESCAPES), _PY_314 if escape == "z" else _PY_310
    if (flags := match["flags"]) is not None:
        return None if "x" in flags else (not _RUST_REJECTED_FLAGS.isdisjoint(flags), _PY_310)
    if group := match["group"]:
        return True, _PY_311 if group == ">" else _PY_310
    rejected = match["brace"] is not None or _exceeds(match["lower"], match["upper"])
    return rejected, _PY_311 if match["possessive"] else _PY_310


def scan_regex_syntax(pattern: str, *, read_verbose: bool = False) -> tuple[bool, tuple[int, int]] | None:
    r"""Return whether the Rust regex crate rejects a pattern's syntax, and the oldest Python that parses it.

    The scan follows the Rust grammar of every pydantic-core release from 2.3.0 on, so it never reports a
    pattern Rust accepts. Capture names such as ``(?P<ids[]>...)``, nested and POSIX character classes, braced
    escapes such as ``\p{L}``, ``\x{41}`` or ``\b{start}``, and counted repetitions with whitespace are
    consumed whole, with separate tokens inside and outside character classes. It reports backreferences and
    octal escapes, ``\N{...}``, ``\Z``, the letters it reads after a backslash nowhere (``\k``, ``\c``, ``\e``) and a
    non-ASCII character there (``\é``), ``[\b]``, ``(?P=name)``, atomic groups, conditionals, comments, the ``a`` and
    ``L`` flags, braces that cannot start a counted repetition, counted repetitions whose minimum
    exceeds their maximum (``a{ 3 , 2 }``, which Python's ``re`` reads as text), hexadecimal escapes of a
    surrogate or of a code point past U+10FFFF (``\uD800``, which Python's ``re`` reads as that surrogate) and, in a
    pattern that is not verbose, what ``_rust_rejects_beyond_tokens`` reads: Unicode properties Rust does not
    implement, a class escape as the end of a range and counted repetitions past Rust's compiled-size limit. Atomic
    groups and possessive quantifiers need Python 3.11, and ``\z`` needs Python 3.14. Returns None for verbose
    patterns, whose whitespace and comments the scan does not model, unless ``read_verbose`` reads the ones that
    start with a global ``(?x)`` group. Their comments run to the end of the line, also inside a character class,
    where Rust then reports the class unclosed; any other flag group that mentions ``x`` still gives None.
    """
    if (tokens := _scan_tokens(pattern, read_verbose=read_verbose)) is None:
        return None
    return (
        tokens.rejected or (tokens.depth > 0 if tokens.verbose else _rust_rejects_beyond_tokens(pattern)),
        tokens.minimum_python,
    )


@record
class _TokenScan:
    """What the token scan of ``scan_regex_syntax`` finds in a pattern.

    ``compact`` is the pattern as Rust reads it without its whitespace and comments: the pattern itself unless it is
    verbose, else its tokens with the ``x`` flag left out of its flag group. Rust drops whitespace and comments inside
    a class too, and reads a counted repetition with whitespace in it (``a{1, 3}``) as a count.
    """

    rejected: bool
    minimum_python: tuple[int, int]
    depth: int
    verbose: bool
    compact: str


def _scan_tokens(pattern: str, *, read_verbose: bool) -> _TokenScan | None:
    """Return what the token scan of ``scan_regex_syntax`` finds (``_TokenScan``)."""
    rejected = False
    minimum_python = _PY_310
    depth = 0
    position = 0
    token, class_token = _REGEX_TOKEN, _REGEX_CLASS_TOKEN
    if not read_verbose or (start := _compiled(_VERBOSE_FLAGS).match(pattern)) is None:
        compact = None
    else:
        rejected = not _RUST_REJECTED_FLAGS.isdisjoint(start["flags"])
        flags = start["flags"].replace("x", "")
        compact = [f"(?{flags})" if flags else ""]
        position = start.end()
        token, class_token = _REGEX_VERBOSE_TOKEN, _REGEX_VERBOSE_CLASS_TOKEN
    while (match := _compiled(class_token if depth else token).search(pattern, position)) is not None:
        if compact is not None:
            counted = not depth and match["lower"] is not None
            text = "" if match["comment"] else _without_space(match.group()) if counted else match.group()
            compact += (_without_space(pattern[position : match.start()]), text)
        position = match.end()
        if depth or match["open"]:
            depth += bool(match["open"]) - bool(depth and match["close"])
            rejected |= _rust_rejects_escape(match["escape"], _RUST_REJECTED_CLASS_ESCAPES)
            rejected |= _names_no_scalar_value(match["code"])
            continue
        if (requirements := _regex_token_requirements(match)) is None:
            return None
        rejected |= requirements[0]
        minimum_python = max(minimum_python, requirements[1])
    if verbose := compact is not None:
        compact.append(_without_space(pattern[position:]))
    return _TokenScan(
        rejected=rejected,
        minimum_python=minimum_python,
        depth=depth,
        verbose=verbose,
        compact="".join(compact) if compact is not None else pattern,
    )


def _without_space(text: str) -> str:
    """Return the text of a verbose pattern without the whitespace and comments Rust drops from it."""
    return _compiled(_VERBOSE_SPACE_RUN).sub("", text)


_ESCAPE: Final = r"(?s)\\(?:[pP](?:\{[^}]*\}|.?)|[xuU]\{|.)"
_CLASS_ESCAPES: Final = frozenset("wWdDsS")
_UNIMPLEMENTED_PROPERTIES: Final = frozenset({"alnum", "blank", "graph", "print", "xdigit", "all"})
"""The UTS #18 compatibility properties Rust's regex crate does not implement, and Java's ``all``, loosely named."""
_PYTHON_REJECTED_ESCAPES: Final = frozenset("ceghijklmopqyCEFGHIJKLMOPQRTVXY")
"""The letters Python's ``re`` reads after a backslash nowhere, on every Python from 3.10 on, ``p`` and ``P`` too."""
_BRACED_CODES: Final = frozenset({"x{", "u{", "U{"})
_PYTHON_CLASS: Final = r"(?<!\\)(?:\\\\)*\[\^?\]?(?:[^\\\]]|\\.)*\]"
_CLASS_ITEM: Final = (
    rf"(?s:{_CODE_ESCAPE}|"
    r"\\(?:x[0-9A-Fa-f]{2}|[0-3][0-7]{2}|[0-7]{1,2}|N\{[^}]*\}|[pP](?:\{[^}]*\}|.?)|.?)|.)"
)
_CLASS_RANGE: Final = rf"(?s)({_CLASS_ITEM})(?:-({_CLASS_ITEM}))?"
r"""A member of a class: an item (a character or an escape, ``\pL``, ``\p{L}``, ``\x41`` whole) or a range of two."""
_SIZE_THRESHOLDS: Final = MappingProxyType({
    "w": 218,
    "W": 233,
    "d": 2256,
    "D": 899,
    "s": 15420,
    "S": 5449,
    "dot": 10878,
    "literal": 327674,
})
r"""The copies of an atom from which Rust's compiled-size limit (10 MiB) refuses a pattern, by the kind of the atom.

Each is the largest count, required (``a{N}``) or optional (``a{0,N}``), that a pydantic-core release from 2.10 to
2.50 still refuses for one repetition of the atom alone: ``\w`` and a class of it and ASCII (``w``), ``\W``, ``\d``,
``\D``, ``\s``, ``\S``, any character (``dot``, also a negated class) and a literal or anything else (``literal``).
The scan compares each repetition with the count of its atom alone (``_SizeScan``): the reading shipped since 0.92.0,
kept for its answers. It is no bound of what Rust compiles: a class can compile to less than its escape
(``[\w&&[a-z]]{300}``, ``[^\x00-\x7F]{10900}``), and so can an alternation (``(\w|\W){300}``) or a pattern Rust
searches as literals (``a|ab\w{300}``); all of these compile. The bound is ``_CERTAIN_THRESHOLDS``.
"""
_CERTAIN_THRESHOLDS: Final = MappingProxyType({
    "w": 218,
    "W": 234,
    "d": 2275,
    "D": 904,
    "s": 17247,
    "S": 5774,
    "pL": 254,
    "PL": 251,
    "pM": 577,
    "PM": 398,
    "pN": 1133,
    "PN": 544,
    "pP": 939,
    "PP": 485,
    "pS": 692,
    "PS": 506,
    "pZ": 18280,
    "PZ": 5890,
    "pC": 251,
    "PC": 215,
    "dot": 10878,
})
r"""The copies of the smallest atom of a kind from which Rust's compiled-size limit refuses a pattern.

A kind is a class escape (``w`` is ``\w``), a major general category (``pL`` is ``\p{L}``, ``PL`` is ``\P{L}``) or
every character (``dot``). Each count is the first that a pydantic-core release from 2.0 to 2.50 refuses, the largest
over the releases, for one repetition of the smallest atom of the kind, anchored at either end or not: its class
without any ASCII character, as each ASCII range adds to a copy (``_RANGE_BYTES``), and for ``dot`` every character,
which has one. The escape alone, a class of it with ASCII characters and either under ``(?i)`` never compile to less
(measured). Rust compiles each copy anew, so the copies of repetitions, each over the count of its kind, add up
(measured for every pair of kinds on 2.0, 2.3, 2.23 and 2.50). A first refused count bounds one copy only up to the
few states of the measured pattern around it, and what a copy compiles to moves a little with where its states sit,
so their sum reports a pattern only past ``_CERTAIN_LIMIT``. An atom of no kind here has no measured least size and
adds nothing.
"""
_CASED_THRESHOLDS: Final = MappingProxyType({
    "pLu": 399,
    "pLl": 385,
    "pL pN": 229,
    "pL pN pZ": 228,
    "pL pM pN pP pS pZ": 215,
    "pL pM pN pP pS": 215,
    "d pL pM": 222,
    "pL pN pP": 217,
    "pL pM pN pP pS s": 215,
    "d pL": 243,
    "pL pN s": 228,
})
r"""More kinds of ``_CERTAIN_THRESHOLDS``, measured alike, that count only in a pattern whose flags never fold case.

The uppercase and the lowercase letters (``pLu``, ``pLl``), which ``(?i)`` turns into every cased letter, far
cheaper, and the unions of general categories and class escapes that schemas write (``pL pN`` is ``[\p{L}\p{N}]``,
named by its members): a union compiles to more than its largest member, by an amount only a measured row bounds.
"""
_STRICT_THRESHOLDS: Final = MappingProxyType({
    "w": 210,
    "W": 226,
    "d": 2060,
    "D": 827,
    "s": 17247,
    "S": 5772,
    "pL": 245,
    "PL": 245,
    "pM": 559,
    "PM": 387,
    "pN": 1078,
    "PN": 515,
    "pP": 905,
    "PP": 466,
    "pS": 674,
    "PS": 498,
    "pZ": 18279,
    "PZ": 5890,
    "pC": 244,
    "PC": 207,
    "dot": 10877,
    "pLu": 396,
    "pLl": 380,
    "pL pN": 220,
    "pL pN pZ": 220,
    "pL pM pN pP pS pZ": 207,
    "pL pM pN pP pS": 207,
    "d pL pM": 215,
    "pL pN pP": 210,
    "pL pM pN pP pS s": 206,
    "d pL": 235,
    "pL pN s": 220,
    "d pP": 734,
    "pN s": 1040,
    "d s": 1872,
    "pL pM s": 221,
    "pL pM pN": 204,
    "pL pM pP": 215,
    "pL pN pP s": 209,
    "pL pM": 222,
    "pL pP": 225,
    "pL pS": 208,
    "pLl pLu": 1073,
    "pP s": 896,
    "pL s": 244,
    "pL pM pN s": 203,
    "pHan pHiragana pKatakana": 2097,
    "pLatin s": 3209,
    "pHan": 2891,
    "pHiragana": 14133,
    "pKatakana": 8584,
    "pHangul": 7195,
    "pCyrillic": 8427,
    "pGreek": 4668,
    "pLatin": 3681,
    "pArabic": 2923,
    "pHebrew": 17894,
    "pThai": 45197,
    "pDevanagari": 19563,
    "pCn": 247,
    "PCn": 206,
    "pAssigned": 206,
    "PAssigned": 247,
    "pID_Continue": 212,
    "PID_Continue": 229,
    "pXID_Continue": 210,
    "PXID_Continue": 227,
    "pID_Start": 244,
    "PID_Start": 244,
    "pXID_Start": 242,
    "PXID_Start": 243,
    "pAlphabetic": 223,
    "PAlphabetic": 236,
    "pLowercase": 372,
    "PLowercase": 328,
    "pUppercase": 388,
    "PUppercase": 341,
    "pWhite_Space": 15420,
    "PWhite_Space": 5449,
    "pEmoji": 1372,
    "PEmoji": 1016,
    "pDefault_Ignorable_Code_Point": 7105,
    "PDefault_Ignorable_Code_Point": 2495,
    "pChanges_When_Casefolded": 418,
    "PChanges_When_Casefolded": 367,
    "pChanges_When_Lowercased": 428,
    "PChanges_When_Lowercased": 374,
    "pLm": 2101,
    "PLm": 977,
    "pLo": 307,
    "PLo": 285,
    "pMn": 541,
    "PMn": 363,
    "pMc": 1015,
    "PMc": 657,
    "pNl": 9421,
    "PNl": 3295,
    "pNo": 2051,
    "PNo": 952,
    "pPd": 7527,
    "PPd": 2902,
    "pPs": 2876,
    "PPs": 1734,
    "pPo": 934,
    "PPo": 486,
    "pSm": 2645,
    "PSm": 1507,
    "pSc": 6078,
    "PSc": 2220,
    "pSo": 800,
    "PSo": 618,
    "pZs": 18332,
    "PZs": 5768,
    "pCf": 5873,
    "PCf": 2194,
    "pCo": 12137,
    "PCo": 8768,
    "pLt": 18996,
    "PLt": 6183,
    "pCommon": 830,
    "PCommon": 673,
    "pInherited": 4350,
    "PInherited": 1940,
    "pGrapheme_Base": 189,
    "PGrapheme_Base": 209,
    "pGrapheme_Extend": 518,
    "PGrapheme_Extend": 353,
    "pMath": 1460,
    "PMath": 1120,
    "pDash": 6425,
    "PDash": 2603,
    "pCase_Ignorable": 427,
    "PCase_Ignorable": 300,
    "pCased": 1009,
    "PCased": 843,
    "pEmoji_Presentation": 2170,
    "PEmoji_Presentation": 1533,
    "pExtended_Pictographic": 2062,
    "PExtended_Pictographic": 1497,
    "pAny": 10878,
    "PAny": 163837,
    "pASCII": 145633,
    "PASCII": 11300,
    "PHan": 2886,
    "PLatin": 2135,
})
r"""The copies of the smallest atom of a kind from which pydantic-core 2.27.0 to 2.50.5 refuse a pattern (``_STRICT``).

The releases of Pydantic 2.10 to 2.14 refuse from the same count, from 1 to 10 % fewer copies than 2.20 and 2.23
(Pydantic 2.8 and 2.9), whose counts ``_CERTAIN_THRESHOLDS`` holds; each count is measured as there, on 2.27.0 and
2.50.5: the kinds of ``_CERTAIN_THRESHOLDS`` and of ``_CASED_THRESHOLDS`` and more unions of them, named by their
members, without their ASCII characters; scripts (``pHan`` is ``\p{Han}``) and other properties and their negations
alone, with them, as no ASCII range of theirs is counted on top.
"""
_STRICT_FOLDED_THRESHOLDS: Final = MappingProxyType({"pLu": 980, "pLl": 1086})
r"""The counts of ``_STRICT_THRESHOLDS`` that a flag folding case lowers, measured as ``(?i)^\p{Lu}{1,N}$``.

Under it ``\p{Lu}`` and ``\p{Ll}`` are every cased letter, which compiles to less; every other kind keeps its row.
"""
_LIMIT_BYTES: Final = 10 * 1024 * 1024
"""Rust's compiled-size limit in bytes, which pydantic-core keeps."""
_SIZE_LIMIT: Final = math.lcm(
    _LIMIT_BYTES,
    *_SIZE_THRESHOLDS.values(),
    *_CERTAIN_THRESHOLDS.values(),
    *_CASED_THRESHOLDS.values(),
    *_STRICT_THRESHOLDS.values(),
    *_STRICT_FOLDED_THRESHOLDS.values(),
)
"""Rust's compiled-size limit, in a unit that makes a byte and the size of one copy of every kind a whole number."""
_RANGE_BYTES: Final = 34
r"""The bytes each ASCII range of an atom adds to one copy of it (``\w`` has four: ``0-9``, ``A-Z``, ``_``, ``a-z``).

A range is a byte-range state and an alternative of the class's union in the reverse automaton: 36 bytes on every
character, ``\s`` and ``\S`` on 2.3 to 2.50, from 34.3 on ``\p{Z}``, the least, and 64 on 2.0. Under the flag ``i``,
which folds the ASCII letters of a class, no range is counted.
"""
_OPTIONAL_BYTES: Final = 38
r"""The bytes each optional copy of a counted repetition (``a{1,5}`` has four) adds: a union state with two branches.

Measured: 40 on every character on 2.3 to 2.50, from 38.3 on ``\p{Z}``, the least, and 32 on 2.0, whose copies are
far larger than the counts of ``_CERTAIN_THRESHOLDS`` say.
"""
_CERTAIN_LIMIT: Final = _SIZE_LIMIT * 101 // 100
r"""The certain size from which a pattern passes Rust's compiled-size limit on every release: the limit and 1 %.

Measured on 2.3, 2.16 and 2.23, the releases whose counts the table holds: one copy of the cheapest class of a kind
compiles to at most 0.017 % less than the limit over its count (``\p{N}`` without its ASCII digits), and a block of
copies of half the limit to at most 0.05 % of the limit less than alone, by where its states sit. The margin is nine
times what both take from two such blocks, and stays below the 2.7 % by which the smallest pattern of #6877 passes
the limit.
"""
_MEMBER_ALIASES: Final = MappingProxyType({"pNd": "d", "PNd": "D"})
"""The members of a class that are a kind of ``_CERTAIN_THRESHOLDS`` by another name (``_member``)."""
_SIZES: Final = MappingProxyType({kind: _SIZE_LIMIT // count for kind, count in _SIZE_THRESHOLDS.items()})
"""The size one copy of an atom of a kind counts as in a repetition read alone (``_SIZE_THRESHOLDS``)."""
_CERTAIN_SIZES: Final = MappingProxyType({kind: _SIZE_LIMIT // count for kind, count in _CERTAIN_THRESHOLDS.items()})
"""The size one copy of an atom of a kind compiles to at least (``_CERTAIN_THRESHOLDS``)."""
_CASED_SIZES: Final = MappingProxyType({
    **_CERTAIN_SIZES,
    **{kind: _SIZE_LIMIT // count for kind, count in _CASED_THRESHOLDS.items()},
})
"""The least sizes of ``_CERTAIN_SIZES`` and of ``_CASED_THRESHOLDS``, in a pattern whose flags never fold case."""
_RANGE_SIZE: Final = _SIZE_LIMIT // _LIMIT_BYTES * _RANGE_BYTES
"""The size an ASCII range adds to one copy of an atom (``_RANGE_BYTES``)."""
_OPTIONAL_SIZE: Final = _SIZE_LIMIT // _LIMIT_BYTES * _OPTIONAL_BYTES
"""The size an optional copy adds to a counted repetition (``_OPTIONAL_BYTES``)."""
_BYTE_SIZE: Final = _SIZE_LIMIT // _LIMIT_BYTES
"""The size of one byte of a compiled pattern."""
_STRICT_OPTIONAL_SIZE: Final = 40 * _BYTE_SIZE
"""The size an optional copy adds in the strict reading: 40 bytes on 2.27.0 and 2.50.5 (``a+`` is ``a`` and 40)."""
_STRICT_RANGE_SIZE: Final = 36 * _BYTE_SIZE
"""The size each ASCII range of an atom adds in the strict reading: 36 bytes on 2.27.0 and 2.50.5, measured."""
_CLASS_SIZE: Final = 64 * _BYTE_SIZE
"""The size of a class of two ASCII characters or more before its ranges: 64 bytes, measured."""
_ASCII_CLASS_RANGE_SIZE: Final = 8 * _BYTE_SIZE
"""The size each range of a class of ASCII characters alone adds (``[a-z]`` 72 bytes, ``[a-zA-Z0-9]`` 88)."""
_LITERAL_SIZE: Final = 32 * _BYTE_SIZE
"""The size of one ASCII character, a literal or a class of it (``a`` 32 bytes), measured."""
_ASCII: Final = (1 << 128) - 1
"""The ASCII characters as bits, bit ``n`` for code point ``n``."""
_ASCII_MEMBERS: Final = MappingProxyType({
    "w": "0-9A-Z_a-z",
    "d": "0-9",
    "s": "\t-\r ",
    "pL": "A-Za-z",
    "pM": "",
    "pN": "0-9",
    "pP": "!-#%-*,-/:;?@[-]_{}",
    "pS": "$+<->^`|~",
    "pZ": " ",
    "pC": "\x00-\x1f\x7f",
    "pLu": "A-Z",
    "pLl": "a-z",
})
"""The ASCII characters of a class escape or a general category, as a class writes them; its negation has the rest."""
_CONTROL_ESCAPES: Final = MappingProxyType({"a": 7, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13})
"""The letters after a backslash that name an ASCII control character."""
_SIZE_QUANTIFIER: Final = r"\{\s*(?P<lower>[0-9]+)\s*(?:(?P<comma>,)\s*(?P<upper>[0-9]*)\s*)?\}[?+]?|[*+?][?+]?"
_ASCII_FLAG_GROUP: Final = r"\(\?[A-Za-z]*-[A-Za-z]*u"
_VERBOSE_FLAG_GROUP: Final = r"\(\?[A-Za-z-]*x"
_PYTHON_REJECTED_FLAGS: Final = r"\(\?[A-Za-z]*-[A-Za-z]*[auL]"
_PYTHON_GRAMMAR_PART: Final = (
    r"(?s)\\(?:[1-7][0-7]{2}|(?P<reference>[1-9][0-9]?)|0[0-7]{0,2}|x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8}"
    r"|N\{[^}]*\}?|(?P<assertion>[bBAZz])|.?)"
    r"|\[\^?\]?(?:[^\\\]]|\\.)*(?:\]|(?P<unclosed>))"
    r"|\(\?P=(?P<named_reference>[^)]*)\)"
    r"|(?P<open>\((?:\?(?:(?P<behind><[=!])|(?P<ahead>[=!])|P<(?P<name>[^>]*)>"
    r"|(?P<skipped>#(?:[^\\)]|\\.)*\)|[aiLmsux-]*\))|[aiLmsux-]*:|>|(?P<other>.?)))?)"
    r"|(?P<repeat>(?:[*+?]|\{(?:(?P<count>[0-9]+)|(?P<lower>[0-9]*),(?P<upper>[0-9]*))\})[?+]?)"
    r"|(?P<edge>[\^$])|(?P<bar>\|)|(?P<close>\))|."
)
"""A part of Python's grammar outside a class: an escape whole, a class, a group's start or end, a repetition."""
_PYTHON_REPEATS: Final = MappingProxyType({"*": (0, math.inf), "+": (1, math.inf), "?": (0, 1)})
"""The least and the greatest count of each repetition of one character."""
_SIZE_ESCAPE: Final = rf"(?s){_HEXADECIMAL_ESCAPE}|\\(?:[pP](?:\{{[^}}]*\}}|.?)|.)|\\"
"""An escape, a hexadecimal one whole (``\\u00e9``), or the backslash that ends a pattern alone."""
_ZERO_WIDTH_ESCAPES: Final = frozenset("bBAzZ<>")
"""The letters after a backslash of an atom that matches no character, which Rust compiles to no copy of one."""
_ZERO_WIDTH: Final = frozenset("^$")
"""The characters of an atom that matches no character outside an escape; any other one consumes a character."""
_SEQUENCE_ENDS: Final = frozenset({"", "|", ")"})
"""What ends a sequence of a pattern: its end, the next branch or the end of its group."""
_GROUP_PREFIX: Final = r"\((?:\?(?:<?[=!]|P?<[^>]*>|[A-Za-z-]*:|>))?"
_BRANCH_START: Final = r"[0-9A-Za-z]"
"""The letter or digit a branch of an alternation starts with."""
_SET_SYNTAX: Final = r"\[|&&|--|~~"
"""What may make a class smaller than its members: a nested or POSIX class, a set operation."""
_ANCHORED: Final = r"\A\^|(?<!\\)(?:\\\\)*\$\Z"
"""A pattern that starts with ``^`` or ends with ``$``: with an assertion in it, Rust compiles all of the pattern."""
_LITERAL_SEARCH: Final = r"\||[?*+}]\?|\(\?[A-Za-z-]*U"
r"""What may let Rust search a pattern that holds no assertion as literals alone, compiling none of it.

An alternation whose earlier branch always matches first (``a|ab\w{300}``) and a lazy quantifier, also under the flag
``U`` (``a(?:b\w{300})??``): the part that never matches is not compiled, whatever its size.
"""


def _escapes(text: str) -> Iterator[str]:
    """Yield each escape of a pattern, read from its start so that an escaped backslash escapes nothing else."""
    return (match.group() for match in _compiled(_ESCAPE).finditer(text) if match.group().startswith("\\"))


def _rust_rejects_property(escape: str) -> bool:
    r"""Return whether Rust rejects a ``\p`` escape: a name it does not implement, or one letter that is no letter."""
    if escape.startswith("{", 2):
        name = escape[3:-1].replace(" ", "").replace("_", "").replace("-", "").lower()
        return name in _UNIMPLEMENTED_PROPERTIES or name.startswith("java")
    return not escape[2:].isascii() or not escape[2:].isalpha()


def _is_class_set(item: str) -> bool:
    r"""Return whether an item of a class is a class escape or a property (``\w``, ``\pL``, ``\p{L}``)."""
    return item[1:] in _CLASS_ESCAPES or (bool(item[2:]) and item[1] in "pP")


def _class_escape_ranges(pattern: str, *, rust: bool) -> bool:
    r"""Return whether a class uses a class escape as a boundary of a range (``[\w- ]``, ``[a-\w]``) in an engine.

    A boundary is a class escape or a property, in braces (``[\p{L}-_]``) or of one letter (``[\pL-_]``). An escape of
    one character is an item, whatever its length (``\x7a``, ``\u{7a}``): ``[a-\x7a-\w]`` has one range. Two hyphens are
    a difference in Rust (``[\pL\pP--_]`` compiles), so a property of
    one letter before them starts no range; the other starts keep their answer there (``[\w--_]`` and ``[\p{L}--_]``
    compile too, and are read as ranges). A range is read from the item after the end of the last one: ``[a-c-\w]``
    has one range. Rust reads more than that: a doubled ``-``, ``&`` or ``~`` is an operation (``[a-z--\w]`` and
    ``[a&&-\w]`` have no range), the ``]`` that opens a class is no item, and a ``[`` opens a nested class, with its own
    ``^`` (``[[-\w]]``); Python's ``re`` reads each of them as a character.
    """
    for match in _compiled(_PYTHON_CLASS).finditer(pattern):
        body = match.group()
        members = body[body.index("[") + 1 : -1].removeprefix("^")
        tokens = _compiled(_CLASS_ITEM).findall(members.removeprefix("]") if rust else members)
        position = 0
        while position + 2 < len(tokens):
            start, hyphen, end = tokens[position : position + 3]
            if rust and start == hyphen and start in "-&~":
                position += 2
            elif rust and start == "[":
                position += 1 + (hyphen == "^")
            elif hyphen != "-":
                position += 1
            elif _is_class_set(end) or (
                _is_class_set(start) and (start[1:] in _CLASS_ESCAPES or start[3:] or end != "-")
            ):
                return True
            else:
                position += 3
    return False


@final
class _PythonGroup:
    """A group the reader of Python's grammar is in: what it captures, its lookaround and the widths read so far."""

    def __init__(self, index: int | None, lookaround: str, outer_behind: int | None) -> None:
        self.index = index
        self.lookaround = lookaround
        self.outer_behind = outer_behind
        self.branches: list[tuple[int, float]] = []
        self.low = 0
        self.high: float = 0
        self.last: tuple[int, float] = (0, 0)

    def add(self, width: tuple[int, float]) -> None:
        """Count the last atom of the branch and start the next one, of ``width``."""
        self.low += self.last[0]
        self.high += self.last[1]
        self.last = width

    def repeat(self, lower: int, upper: float) -> None:
        """Repeat the last atom from ``lower`` to ``upper`` times, counting its width as Python's ``re`` does."""
        low, high = self.last
        self.last = (low * lower, 0 if 0 in {high, upper} else high * upper)

    def branch(self) -> None:
        """End a branch of the group."""
        self.add((0, 0))
        self.branches.append((self.low, self.high))
        self.low, self.high = 0, 0

    def width(self) -> tuple[int, float]:
        """End the last branch and return the least and the greatest width of the group."""
        self.branch()
        return min(low for low, _ in self.branches), max(high for _, high in self.branches)


@final
class _PythonGrammar:
    """Read the groups, references and widths of a pattern as Python's parser does, one part at a time."""

    def __init__(self) -> None:
        self.groups = [_PythonGroup(None, "", None)]
        self.widths: dict[int, tuple[int, float] | None] = {}
        self.names: dict[str, int] = {}
        self.behind: int | None = None

    def read(self, part: re.Match[str]) -> bool | None:
        """Return True where the part makes Python reject the pattern, False where it ends the reading undecided."""
        if part["unclosed"] is not None:
            return True
        if part["other"] is not None:
            return part["other"] == "<"
        group = self.groups[-1]
        if part["reference"] or part["named_reference"] is not None:
            return self._reference(part)
        if part["close"]:
            return self._close()
        if part["open"] is not None:
            if part["skipped"] is None:
                self._open(part)
        elif part["bar"]:
            group.branch()
        elif part["repeat"] is not None:
            group.repeat(*(_PYTHON_REPEATS.get(part["repeat"][0]) or _counted(part)))
        else:
            group.add((0, 0) if part["assertion"] or part["edge"] else (1, 1))
        return None

    def _reference(self, part: re.Match[str]) -> bool | None:
        """Read a reference, which needs its group closed before it and, in a lookbehind, defined before that."""
        index = int(part["reference"]) if part["reference"] else self.names.get(part["named_reference"], 0)
        if (width := self.widths.get(index)) is None or (self.behind is not None and index > self.behind):
            return True
        self.groups[-1].add(width)
        return None

    def _open(self, part: re.Match[str]) -> None:
        """Open a group, numbering it where it captures."""
        index = None
        if part["open"] == "(" or part["name"] is not None:
            index = len(self.widths) + 1
            self.widths[index] = None
            if part["name"] is not None:
                self.names[part["name"]] = index
        lookaround = "behind" if part["behind"] else "ahead" if part["ahead"] else ""
        self.groups.append(_PythonGroup(index, lookaround, self.behind))
        if lookaround == "behind" and self.behind is None:
            self.behind = len(self.widths)

    def _close(self) -> bool | None:
        """Close a group: a lookbehind needs one width, and a ``)`` that closes no group is rejected."""
        if len(self.groups) == 1:
            return True
        closed = self.groups.pop()
        low, high = closed.width()
        if closed.lookaround == "behind":
            if low != high:
                return True
            self.behind = closed.outer_behind
        if closed.index is not None:
            self.widths[closed.index] = (low, high)
        self.groups[-1].add((0, 0) if closed.lookaround else (low, high))
        return None


def _counted(part: re.Match[str]) -> tuple[int, float]:
    """Return the least and the greatest count of a counted repetition that Python's ``re`` reads."""
    if part["count"]:
        return int(part["count"]), int(part["count"])
    return int(part["lower"] or 0), int(part["upper"]) if part["upper"] else math.inf


def _python_grammar_rejects(pattern: str) -> bool:
    r"""Return whether Python's ``re`` rejects a pattern that is not verbose for its groups, classes or repetitions.

    A named group of ECMA-262 (``(?<name>...)``), a class the first ``]`` leaves open (``[^]``, ``[]``), a reference
    to a group not closed before it (``\1(a)``, ``(a\1)``) or defined in its lookbehind (``(?<=(a)\1)``), a
    lookbehind whose width varies (``(?<=a+)``) and a ``)`` that closes no group fail on every Python from 3.10 on.
    The reader follows Python's parser on a pattern it compiles, so it reports none of those there; a conditional
    group or another extension ends the reading undecided. Each part holds a character at least, so the parts found
    one after another cover the pattern.
    """
    grammar = _PythonGrammar()
    for part in _compiled(_PYTHON_GRAMMAR_PART).finditer(pattern):
        if (decided := grammar.read(part)) is not None:
            return decided
    return False


def python_rejects(pattern: str) -> bool:
    r"""Return whether Python's ``re`` rejects a pattern on every Python from 3.10 on, decided statically.

    It rejects any ``\p`` or ``\P``, a braced hexadecimal escape (``\x{41}``), a class escape as the start of a range,
    a flag group that turns ``a``, ``u`` or ``L`` off, the letters it reads after a backslash nowhere and what its
    grammar refuses (``_python_grammar_rejects``), such as the named group ``(?<name>...)`` of ECMA-262. A verbose
    pattern is never decided, as a comment may hold any text.
    """
    if _compiled(_VERBOSE_FLAG_GROUP).search(pattern) is not None:
        return False
    return (
        _class_escape_ranges(pattern, rust=False)
        or _compiled(_PYTHON_REJECTED_FLAGS).search(pattern) is not None
        or any(escape[1] in _PYTHON_REJECTED_ESCAPES or escape[1:] in _BRACED_CODES for escape in _escapes(pattern))
        or _python_grammar_rejects(pattern)
    )


@cache
def _rust_rejects_beyond_tokens(pattern: str) -> bool:
    """Return whether Rust rejects a pattern that is not verbose for what the token scan does not read.

    A Unicode property Rust does not implement (``_rust_rejects_property``), a class escape as the start of a range
    and counted repetitions past the compiled-size limit (``_exceeds_compiled_size``).
    """
    return (
        any(escape[1] in "pP" and _rust_rejects_property(escape) for escape in _escapes(pattern))
        or _class_escape_ranges(pattern, rust=True)
        or _exceeds_compiled_size(pattern)
    )


@record
class _SizeReading:
    r"""How ``_SizeScan`` prices a pattern against Rust's compiled-size limit: today's reading or the strict one.

    ``sizes`` and ``folded_sizes`` hold the least size of one copy of each kind, its own and under a flag that folds
    case; ``held`` the members a member holds, which a class of both drops. A union with no row of its own counts
    nothing, or the sum of its members' rows where ``sums_unions``; a property with no row makes its class count
    nothing, or adds ``unknown_member``. Each ASCII range adds ``range_size``, also under a flag that folds case where
    ``folds``. ``code_points`` prices the ASCII characters of a class, a literal and a ``\\u`` escape, and those beyond
    ASCII nothing; without it a class holding one beyond ASCII or a hexadecimal escape counts nothing. ``optional_size``
    is what each optional copy adds, ``loop_optional`` the optional copies ``+``, ``*`` and ``?`` add. ``branches_add``
    adds every branch of an alternation; without it only branches that start with different letters or digits add, else
    the largest counts. ``counts_last_copy`` counts a single copy that ends a branch; ``searches_literals`` zeroes a
    pattern Rust may search as literals (``_LITERAL_SEARCH``); ``reads_alone`` also compares each repetition read alone
    with ``_SIZE_THRESHOLDS``. A pattern passes the limit from ``limit``.
    """

    sizes: Mapping[str, int]
    folded_sizes: Mapping[str, int]
    held: Mapping[str, frozenset[str]]
    sums_unions: bool
    unknown_member: int | None
    range_size: int
    folds: bool
    code_points: bool
    optional_size: int
    loop_optional: int
    branches_add: bool
    counts_last_copy: bool
    searches_literals: bool
    reads_alone: bool
    limit: int


class _SizeScan:
    """Read what Rust compiles for a pattern against its compiled-size limit, in units of ``_SIZE_LIMIT``.

    Each part of the pattern has three sizes: its largest atom (``_SIZES``), its largest repetition read alone, and
    its certain size, the sum of the copies of its atoms as the reading (``_SizeReading``) prices them. The flags of
    the whole pattern decide what ``.`` matches and whether a flag folds case.
    """

    def __init__(self, pattern: str, reading: _SizeReading) -> None:
        self.pattern = pattern
        self.reading = reading
        self.position = 0
        flags = {letter for group in _compiled(_FLAG_GROUP).finditer(pattern) for letter in group["flags"]}
        self.folded = "i" in flags
        self.sizes = reading.folded_sizes if self.folded else reading.sizes
        self.dot = _ASCII if "s" in flags else _ASCII & ~(1 << ord("\n"))

    def _peek(self) -> str:
        return self.pattern[self.position : self.position + 1]

    def alternation(self) -> tuple[int, int, int, bool]:
        """Return the three sizes of an alternation, and whether each branch holds an atom of a kind outside a group.

        Rust compiles what every branch starts with once, so only the largest branch is certain, unless two branches
        start with different letters or digits: then no branch shares a part and their certain sizes add up. A reading
        whose branches add (``branches_add``) adds them all.
        """
        starts: set[str] = set()
        atom = alone = largest = together = 0
        held = True
        while True:
            if (start := _compiled(_BRANCH_START).match(self.pattern, self.position)) is not None:
                starts.add(start.group().lower())
            branch_atom, branch_alone, certain, branch_held = self._sequence()
            atom = max(atom, branch_atom)
            alone = max(alone, branch_alone)
            largest = max(largest, certain)
            together += certain
            held &= branch_held
            if self._peek() != "|":
                return atom, alone, together if self.reading.branches_add or len(starts) > 1 else largest, held
            self.position += 1

    def _sequence(self) -> tuple[int, int, int, bool]:
        """Return the three sizes of a sequence, and whether it holds an atom of a kind outside a group.

        A counted repetition read alone is its copies of the largest atom it repeats. The certain size adds each
        group, once per copy, and each atom that a repetition copies twice or more or that another part follows,
        with each optional copy (``optional_size``): Rust may compile a single copy that ends a branch into one class
        with the branches beside it, which a reading that counts it (``counts_last_copy``) still counts.
        """
        atom = alone = certain = 0
        held = False
        while (character := self._peek()) not in _SEQUENCE_ENDS:
            part, part_alone, part_certain = self._atom()
            copies, counted, optional = self._quantifier()
            alone = max(alone, part_alone * copies, part * copies * counted)
            if part_certain and (
                self.reading.counts_last_copy or character == "(" or copies > 1 or self._peek() not in _SEQUENCE_ENDS
            ):
                certain += part_certain * copies + self.reading.optional_size * optional
            held |= character != "(" and part_certain * copies > 0
            atom = max(atom, part * bool(copies))
        return atom, alone, certain, held

    def _quantifier(self) -> tuple[int, bool, int]:
        """Return how many copies of the atom Rust compiles, whether a count asks for them, and how many are optional.

        An open-ended repetition (``a{N,}``) compiles at least its ``N`` mandatory copies; ``+``, ``*`` and ``?`` add
        the reading's optional copies (``loop_optional``).
        """
        if (match := _compiled(_SIZE_QUANTIFIER).match(self.pattern, self.position)) is None:
            return 1, False, 0
        self.position = match.end()
        if match["lower"] is None:
            return 1, False, self.reading.loop_optional
        if match["comma"] is None:
            return int(match["lower"]), True, 0
        if match["upper"]:
            return int(match["upper"]), True, int(match["upper"]) - int(match["lower"])
        return max(int(match["lower"]), 1), True, 0

    def _atom(self) -> tuple[int, int, int]:
        """Return the three sizes of one atom, none for one that matches no character.

        An atom that is no group holds no repetition, and its certain size is the least size of one copy: a class, an
        escape and a character are each read as the members of a class (``_class_size``).
        """
        character = self._peek()
        if character == "(":
            return self._group()
        if character == "[":
            end, _ = _class_end(self.pattern, self.position)
            body = self.pattern[self.position : end]
            self.position = end
            negated = body.startswith("[^")
            return _SIZES[_class_kind(body)], 0, self._class_size(body[1 + negated : -1], negated=negated)
        if character == "\\":
            escape = cast("re.Match[str]", _compiled(_SIZE_ESCAPE).match(self.pattern, self.position)).group()
            self.position += len(escape)
            letter = escape[1:2]
            if letter in _ZERO_WIDTH_ESCAPES:
                return 0, 0, 0
            return _SIZES[letter if letter in _CLASS_ESCAPES else "literal"], 0, self._class_size(escape, negated=False)
        self.position += 1
        if character == ".":
            return _SIZES["dot"], 0, self._copy(self.sizes.get("dot", 0), self.dot, dot=True)
        return (0, 0, 0) if character in _ZERO_WIDTH else (_SIZES["literal"], 0, self._literal_size(ord(character)))

    def _literal_size(self, code: int) -> int:
        """Return the least size of one copy of a character, a class of its code point: none beyond ASCII."""
        return self._members_size(set(), 0, 1 << code & _ASCII, negated=False)

    def _class_size(self, members: str, *, negated: bool) -> int:
        r"""Return the least size of one copy of a class of ``members``, negated or not.

        A nested or POSIX class and a set operation (``_SET_SYNTAX``) may make a class smaller than its members, so
        such a class counts nothing, and so does one holding a character beyond ASCII or a hexadecimal escape where
        the reading prices no classes of characters (``code_points``). Each member is a kind (``_member``), a property
        without a row, or a range of code points (``_code_point``), whose ASCII characters count; those beyond ASCII
        count nothing, as what they compile to depends on how their UTF-8 sequences share bytes.
        """
        if _compiled(_SET_SYNTAX).search(members) is not None or (
            not self.reading.code_points
            and (not members.isascii() or _compiled(_HEXADECIMAL_ESCAPE).search(members) is not None)
        ):
            return 0
        kinds: set[str] = set()
        unknown = 0
        characters = 0
        for part in _compiled(_CLASS_RANGE).finditer(members):
            start = _code_point(part[1])
            end = start if part[2] is None else _code_point(part[2])
            if start is None or end is None:
                member = _member(part[1])
                if member in self.reading.sizes:
                    kinds.add(member)
                else:
                    unknown += member.startswith(("p", "P"))
                characters |= _member_ascii(member)
            else:
                characters |= ((1 << end + 1) - (1 << start)) & _ASCII
        return self._members_size(kinds, unknown, characters, negated=negated)

    def _members_size(self, kinds: set[str], unknown: int, characters: int, *, negated: bool) -> int:
        r"""Return the least size of one copy of a class of kinds, unknown properties and ASCII ``characters`` (bits).

        A class that is not negated and holds a kind with its negation (``[\s\S]``) is every character (``dot``).
        A kind another member holds adds nothing (``held``), and a negated class is read as ``_negated_size`` reads
        it. A union is its own row, or the sum of its members' rows (``sums_unions``); a class of no kind is a class of
        its ASCII characters (``_ascii_class_size``).
        """
        reading = self.reading
        if unknown and reading.unknown_member is None:
            return 0
        if not negated and any(_negation(kind) in kinds for kind in kinds):
            return self._copy(self.sizes.get("dot", 0), characters, dot=True)
        for kind in tuple(kinds):
            kinds -= reading.held.get(kind, frozenset())
        if negated:
            return self._negated_size(kinds, unknown, characters)
        unknown_size = unknown * (reading.unknown_member or 0)
        if not kinds:
            return unknown_size + self._ascii_class_size(characters)
        size = self.sizes.get(" ".join(sorted(kinds)))
        if size is None:
            size = sum(self.sizes[kind] for kind in kinds) if reading.sums_unions else 0
        return self._copy(size + unknown_size, characters, dot=False)

    def _negated_size(self, kinds: set[str], unknown: int, characters: int) -> int:
        """Return the least size of one copy of a negated class of kinds, unknown properties and ASCII ``characters``.

        A class of one kind is its negation, and one of code points alone is every character (``dot``) less its ASCII
        ranges, where no flag folds case or the reading folds (``folds``); any other one counts nothing. The ranges are
        those of the ASCII characters the class leaves.
        """
        left = _ASCII & ~characters
        if len(kinds) > 1 or unknown:
            return 0
        if kinds:
            return self._copy(self.sizes.get(_negation(next(iter(kinds))), 0), left, dot=False)
        return self._copy(self.sizes.get("dot", 0), left, dot=True) if self._counts_ranges() else 0

    def _ascii_class_size(self, characters: int) -> int:
        """Return the least size of one copy of a class of ASCII ``characters`` (bits), none without them.

        None without a reading of classes of characters (``code_points``). One character is a literal
        (``_LITERAL_SIZE``), any other class a class and its ranges (``_ASCII_CLASS_RANGE_SIZE``). A flag that folds
        case adds nothing: what it adds is not counted.
        """
        if not self.reading.code_points or not characters:
            return 0
        if characters & (characters - 1) == 0:
            return _LITERAL_SIZE
        return _CLASS_SIZE + _ASCII_CLASS_RANGE_SIZE * _range_count(characters)

    def _copy(self, size: int, characters: int, *, dot: bool) -> int:
        """Return the least size of one copy of an atom of ``size`` that matches the ASCII ``characters`` (bits).

        Each ASCII range counts (``range_size``), past the one of every character for ``dot``, where no flag folds
        case or the reading folds (``folds``).
        """
        if not size or not self._counts_ranges():
            return size
        return size + self.reading.range_size * (_range_count(characters) - dot)

    def _counts_ranges(self) -> bool:
        """Return whether ASCII ranges count: where no flag folds case, or the reading folds (``folds``)."""
        return not self.folded or self.reading.folds

    def _group(self) -> tuple[int, int, int]:
        """Return the three sizes of a group; a group that only sets flags has none."""
        if (flags := _compiled(_FLAG_GROUP).match(self.pattern, self.position)) is not None and flags["end"] == ")":
            self.position = flags.end()
            return 0, 0, 0
        prefix = _compiled(_GROUP_PREFIX).match(self.pattern, self.position)
        self.position = cast("re.Match[str]", prefix).end()
        atom, alone, certain, _ = self.alternation()
        self.position += self._peek() == ")"
        return atom, alone, certain


def _class_kind(body: str) -> str:
    r"""Return the kind of atom a class counts as in a repetition read alone: an escape, any character, or a literal.

    The cheapest of its class escapes; a negated class counts as any character, or as ``\s`` where it holds a class
    escape; a class holding an escape and its negation (``[\s\S]``) counts as any character.
    """
    escapes = {escape[1] for escape in _escapes(body[1:-1]) if escape[1] in _CLASS_ESCAPES}
    if body.startswith("[^"):
        return "s" if escapes else "dot"
    if any(letter in escapes and letter.swapcase() in escapes for letter in "wds"):
        return "dot"
    return max(escapes, key=_SIZE_THRESHOLDS.__getitem__, default="literal")


def _member(escape: str) -> str:
    r"""Return the name of an escape as ``_CERTAIN_THRESHOLDS`` names a kind: ``w`` for ``\w``, ``pL`` for ``\p{L}``.

    The property of decimal digits and its negation (``_MEMBER_ALIASES``) are ``d`` and ``D``: Rust's ``\d`` is that
    general category.
    """
    name = escape[1:2] + escape[2:].strip("{}")
    return _MEMBER_ALIASES.get(name, name)


def _negation(kind: str) -> str:
    r"""Return the kind of the negation of a class escape or a general category: ``W`` for ``w``, ``PL`` for ``pL``."""
    return kind[:1].swapcase() + kind[1:]


def _member_ascii(name: str) -> int:
    """Return the ASCII characters of a class escape or a general category named as ``_member`` names it, as bits.

    Any other escape has none.
    """
    if name in _ASCII_MEMBERS:
        return _ascii_characters(_ASCII_MEMBERS[name])
    if (positive := _negation(name)) in _ASCII_MEMBERS:
        return _ASCII & ~_ascii_characters(_ASCII_MEMBERS[positive])
    return 0


def _class_character(part: str) -> int | None:
    """Return the code point a character of a class or its escape names; None for an escape of a set of them."""
    if len(part) == 1:
        return ord(part)
    letter = part[1:]
    if letter in _CONTROL_ESCAPES:
        return _CONTROL_ESCAPES[letter]
    return None if len(letter) != 1 or letter.isalnum() else ord(letter)


def _code_point(item: str) -> int | None:
    r"""Return the code point an item of a class names (``_class_character``), also as a hexadecimal escape.

    ``\x41``, ``\x{41}``, ``A``, ``\u{41}`` and ``\U00000041``; None for an escape of a set or past U+10FFFF.
    """
    if _compiled(_HEXADECIMAL_ESCAPE).fullmatch(item) is None:
        return _class_character(item)
    return code if (code := int(item[2:].strip("{}"), 16)) <= _LAST_CODE_POINT else None


@cache
def _ascii_characters(members: str) -> int:
    """Return the ASCII characters that a class of plain characters and ranges of them holds, as bits."""
    held = 0
    for part in _compiled(r"(?s)(.)(?:-(.))?").finditer(members):
        held |= (1 << ord(part[2] or part[1]) + 1) - (1 << ord(part[1]))
    return held & _ASCII


def _range_count(characters: int) -> int:
    """Return how many ranges the ASCII characters (bits) make."""
    return (characters & ~(characters << 1)).bit_count()


_LOOSE: Final = _SizeReading(
    sizes=MappingProxyType({**_CASED_SIZES, "s w": _CASED_SIZES["w"]}),
    folded_sizes=MappingProxyType({**_CERTAIN_SIZES, "s w": _CERTAIN_SIZES["w"]}),
    held=MappingProxyType({"w": frozenset({"d"})}),
    sums_unions=False,
    unknown_member=None,
    range_size=_RANGE_SIZE,
    folds=False,
    code_points=False,
    optional_size=_OPTIONAL_SIZE,
    loop_optional=0,
    branches_add=False,
    counts_last_copy=False,
    searches_literals=True,
    reads_alone=True,
    limit=_CERTAIN_LIMIT,
)
r"""Today's reading, shipped since 0.92.0: refused on every supported release (``_exceeds_compiled_size``).

``[\w\s]`` counts as ``\w`` (measured: every release refuses it from fewer copies than ``\w``)."""
_STRICT_SIZES: Final = MappingProxyType({kind: _SIZE_LIMIT // count for kind, count in _STRICT_THRESHOLDS.items()})
"""The least size of one copy of each kind of ``_STRICT_THRESHOLDS``."""
_STRICT: Final = _SizeReading(
    sizes=_STRICT_SIZES,
    folded_sizes=MappingProxyType({
        **_STRICT_SIZES,
        **{
            kind: _SIZE_LIMIT // count - _STRICT_OPTIONAL_SIZE - _STRICT_RANGE_SIZE * _range_count(_member_ascii(kind))
            for kind, count in _STRICT_FOLDED_THRESHOLDS.items()
        },
    }),
    held=MappingProxyType({
        "w": frozenset({"d", "pL", "pLu", "pLl", "pM"}),
        "pL": frozenset({"pLu", "pLl"}),
        "pN": frozenset({"d"}),
        "S": frozenset({"w", "d", "pL", "pLu", "pLl", "pM", "pN", "pP", "pS"}),
    }),
    sums_unions=True,
    unknown_member=min(_STRICT_SIZES.values()),
    range_size=_STRICT_RANGE_SIZE,
    folds=True,
    code_points=True,
    optional_size=_STRICT_OPTIONAL_SIZE,
    loop_optional=1,
    branches_add=True,
    counts_last_copy=True,
    searches_literals=False,
    reads_alone=False,
    limit=_SIZE_LIMIT,
)
r"""The strict reading: refused on some supported release, which pydantic-core 2.27.0 to 2.50.5 bound.

Each kind counts its row (``_STRICT_THRESHOLDS``, under a flag that folds case ``_STRICT_FOLDED_THRESHOLDS``), a
union of kinds its row or the sum of its members' rows, a property without a row the cheapest row, as what is not
measured never counts more than the least it may compile to; the ASCII characters of a class, a literal and a
``\u`` escape count as measured (``_ascii_class_size``), those beyond ASCII nothing, as what they compile to depends
on how their UTF-8 sequences share bytes; every branch adds, ``+``, ``*`` and ``?`` add an optional copy, and nothing is
zeroed for a literal search. Each row is the first count pydantic-core refuses, as the reading only warns. Measured
on 2.27.0 and 2.50.5 (equal) over the issue's patterns and realistic ones (names, slugs, emails, host names, ``.``,
``\p{Han}``, Latin-1): each passes within 1 % of the count pydantic-core first refuses. Past 10,000 copies a class of
characters beyond ASCII passes late or never (Cyrillic with ``\s`` from 13,871, refused from 10,878;
``[\u0020-\uFFFD]`` refused from 13,507), and an alternation passes well before or after it. It is no proof: a
shape it does not read, such as an alternation of loops copied thousands of times, may compile to more than it counts.
"""


def _passes_size_limit(pattern: str, reading: _SizeReading) -> bool:
    r"""Return whether the counted repetitions of a pattern reach the size Rust refuses to compile, as read.

    One repetition does, read alone, when it reaches the copies of its atom (``_SIZE_THRESHOLDS``, ``reads_alone``):
    the copies of a repetition inside another multiply, and a repetition of a group counts as its cheapest atom.
    Several do together when their certain sizes pass the reading's limit (``_SizeScan``). Where a reading zeroes a
    literal search (``searches_literals``), the certain size counts only where Rust compiles all of the pattern: one
    anchored at either end, one without what ``_LITERAL_SEARCH`` reads, or one whose every branch holds an atom of a
    kind outside any group, whose many characters leave no literal Rust could search alone. It does not model what
    Rust compiles to nothing: a repetition of no copy (``\w{120}\w{120}{0}``) and a part that matches nothing
    (``x(?:[^\s\S]\w{120}\w{120})?``). A pattern with a group that turns Unicode off, where ``\w`` and ``.`` are
    ASCII, is not read.
    """
    if _compiled(_ASCII_FLAG_GROUP).search(pattern) is not None:
        return False
    _, alone, certain, held = _SizeScan(pattern, reading).alternation()
    if (
        reading.searches_literals
        and not held
        and _compiled(_ANCHORED).search(pattern) is None
        and _compiled(_LITERAL_SEARCH).search(pattern) is not None
    ):
        certain = 0
    return (reading.reads_alone and alone >= _SIZE_LIMIT) or certain >= reading.limit


def _exceeds_compiled_size(pattern: str) -> bool:
    """Return whether Rust refuses a pattern for its compiled size on every supported release (``_LOOSE``).

    A lower bound of what Rust compiles (``_CERTAIN_THRESHOLDS``, ``_CERTAIN_LIMIT``), which leaves a pattern that
    passes the limit by what it does not count to fail at import.
    """
    return _passes_size_limit(pattern, _LOOSE)


@cache
def may_exceed_size_limit(pattern: str) -> bool:
    """Return whether Rust may refuse a pattern for its compiled size on some supported release (``_STRICT``).

    The pattern is read in the form Rust reads (``_TokenScan``'s ``compact``): a verbose pattern without its whitespace
    and comments. A pattern the token scan does not read, such as one with a scoped ``(?x:...)``, is not read.
    """
    return (tokens := _scan_tokens(pattern, read_verbose=True)) is not None and _passes_size_limit(
        tokens.compact, _STRICT
    )


def pattern_engine(pattern: str, *, row: EngineRow, compiled: bool = True) -> PatternEngine | None:
    """Return the engine a pattern asks of the config that builds it, decided statically.

    A lookaround always needs Python's ``re`` (the ``python-re`` engine), and so does syntax the Rust engine rejects,
    whichever Python reads the pattern (#5636): Rust fails at import on every Python, and ``python-re`` works on the
    ones that parse the syntax. Row ``adapter`` (a schema validator's adapter, 0.87.0) also selects it for a pattern
    the scan cannot read, which includes a verbose pattern. Row ``model`` (the config of a model, or of the models
    that use a type alias, 0.84.0) reads a verbose pattern that starts with ``(?x)`` and keeps the default engine for
    any other one; ``compiled`` tells whether pydantic compiles the pattern (that of a string type), and a pattern it
    does not compile asks for no engine (None) unless it holds a lookaround. A pattern that holds a lone surrogate
    (``holds_lone_surrogate``), which only Python's ``re`` reads as written (#6320), asks for ``python-re`` only where
    the config builds no pattern that the default engine runs as written (``selects_python_engine``): pydantic-core's
    default engine replaces it by U+FFFD on its way to Rust, and no Pydantic builds a ``Field`` with a compiled pattern
    that holds one.
    """
    if has_lookaround(pattern):
        return "python"
    if row == "model" and not compiled:
        return None
    if row == "adapter":
        rejected = (scan := scan_regex_syntax(pattern)) is None or scan[0]
    else:
        rejected = (scan := scan_regex_syntax(pattern, read_verbose=True)) is not None and scan[0]
    if rejected:
        return "python"
    return "surrogate" if holds_lone_surrogate(pattern) else "default"


def asks_python_engine(engine: PatternEngine | None) -> TypeIs[Literal["python"]]:
    """Return whether a pattern that asks ``engine`` of its config (``pattern_engine``) needs Python's ``re``.

    Its syntax needs the engine (``python``): the config selects ``python-re`` for it whatever else it builds, and a
    pattern ``re.compile`` wraps runs on Python's ``re`` whatever the config.
    """
    return engine == "python"


def asks_surrogate_engine(engine: PatternEngine | None) -> TypeIs[Literal["surrogate"]]:
    """Return whether a pattern that asks ``engine`` holds a lone surrogate the default engine reads as U+FFFD."""
    return engine == "surrogate"


def runs_on_default_engine(engine: PatternEngine | None) -> TypeIs[Literal["default"]]:
    """Return whether the default engine runs a pattern that asks ``engine`` as written, and it asks for no other."""
    return engine == "default"


def _rust_rejects(pattern: str) -> bool:
    """Return whether Rust rejects a pattern for certain: a lookaround, syntax the scan reports, or a class left open.

    A verbose pattern is never decided.
    """
    return has_lookaround(pattern) or (
        (scan := scan_regex_syntax(pattern)) is not None
        and (scan[0] or cast("_TokenScan", _scan_tokens(pattern, read_verbose=False)).depth > 0)
    )


def _escaped_class_brackets(pattern: str) -> str | None:
    r"""Return a pattern with each ``[`` inside a class escaped, where only that makes Rust read it as Python does.

    Rust reads a ``[`` inside a class as a nested class, Python's ``re`` and ECMA-262 as the character, so Rust leaves
    ``[[A-Z]`` open and refuses it. Escaped (``[\[A-Z]``), every engine reads the class alike. None where Rust reads
    the pattern as written, where the escaped pattern is still read otherwise, or where Python cannot read it.
    """
    escaped = _compiled(_PYTHON_CLASS).sub(
        lambda match: (
            match.group()[: match.group().index("[") + 1]
            + _compiled(r"(?s)(\\.)|\[").sub(
                lambda inner: inner.group(1) or "\\[", match.group()[match.group().index("[") + 1 :]
            )
        ),
        pattern,
    )
    if escaped == pattern or not _rust_rejects(pattern) or _rust_rejects(escaped) or not _reads_alike(escaped):
        return None
    return escaped


@cache
def read_pattern(pattern: str, engines: frozenset[str]) -> str | None:
    """Return the pattern an output whose models compile patterns on ``engines`` writes for a schema's ``pattern``.

    The engines, at least one, are ``python`` (Python's ``re``) and ``rust`` (pydantic-core's default, beside which
    Pydantic selects ``python-re``). A pattern no engine of the output compiles is left out (None): one that Python's
    ``re`` rejects (``python_rejects``) where Rust rejects it too or is not an engine. Where Rust is the default
    engine, a ``[`` inside a class that leaves the class open for Rust is escaped (``_escaped_class_brackets``).
    Otherwise the pattern is written as the schema writes it. The decision reads the text alone, never an installed
    engine.
    """
    if python_rejects(pattern) and ("rust" not in engines or _rust_rejects(pattern)):
        return None
    if "rust" in engines and (escaped := _escaped_class_brackets(pattern)) is not None:
        return escaped
    return pattern


def selects_python_engine(engines: Iterable[PatternEngine | None], *, surrogates: bool = True) -> bool:
    """Return whether a config selects ``python-re`` for the patterns it builds, given what each asks of it.

    A pattern whose syntax needs the engine selects it. With ``surrogates``, so does a lone surrogate (#6320) where
    every other pattern the config builds holds one too or needs the engine: the default engine reads the surrogate
    as U+FFFD, and switching would change how Python reads another pattern or refuse it at import, so a config that
    builds one the default engine runs as written keeps that engine.
    """
    asked: set[PatternEngine | None] = set()
    for engine in engines:
        if engine == "python":
            return True
        asked.add(engine)
    return surrogates and "surrogate" in asked and "default" not in asked


def control_escapes_keep_meaning(pattern: str) -> bool:
    r"""Return whether a pattern means the same when each control character in it is written as its escape.

    A regex reads ``\t``, ``\n``, ``\f`` and ``\r`` as the character each names, so a pattern may spell them that
    way, but not where the escape would mean another pattern: after a backslash, where the character is what the
    backslash escapes and its escape is a backslash and a letter, and in a verbose pattern, where the character is
    ignored whitespace or ends a comment and its escape matches it. A backspace has no escape that a regex reads as
    it: ``\b`` is a word boundary, and Rust rejects it in a class. The decision reads the text alone, so the engine
    and the Python that read the pattern do not matter.
    """
    if "\x08" in pattern:
        return False
    if _WHITESPACE_CONTROLS.isdisjoint(pattern):
        return True
    return scan_regex_syntax(pattern) is not None and _compiled(_ESCAPED_WHITESPACE_CONTROL).search(pattern) is None


def is_portable_pattern(pattern: str) -> bool:
    """Return whether a pattern runs on the default regex engine of every supported pydantic (row ``adapter``)."""
    return runs_on_default_engine(pattern_engine(pattern, row="adapter"))


_REGEX_META_CHARACTERS: Final = frozenset(r"\.^$*+?{}[]|()")
_HEAD_CHARACTER: Final = r"[^\\.^$*+?{}\[\]|()]|\\[\\.^$*+?{}\[\]|()]"
_LITERAL_PATTERN: Final = rf"(?:{_HEAD_CHARACTER})*"
_QUANTIFIER_STARTS: Final = frozenset("*+?{")
_SINGLE_CLASS: Final = r"(?s)\\[dDwWsSntrfv]|\\x[0-9A-Fa-f]{2}|\[\^?\]?(?:[^\\\[\]]|\\.)*\]"
_PLAIN_REPETITION: Final = r"\{[0-9]+(?:,[0-9]*)?\}"
_NON_ASCII_CLASS_ESCAPE: Final = r"(?<!\\)(?:\\\\)*\\[sSwWdDbB]"
_GROUP_NAME: Final = r"\(\?(?P<python>P?)<(?![=!])(?P<name>[^>()\\]*)>"
_FLAG_GROUP: Final = r"\(\?(?P<flags>[A-Za-z-]*)(?P<end>[:)])"
_SHARED_FLAGS: Final = frozenset("imsxu-")
_BRACED_ESCAPE_LETTERS: Final = frozenset("pPxuUbB")
_PYTHON_ESCAPE_DIFFERENCES: Final = frozenset("pP<>z")
_CLASS_SET_OPERATIONS: Final = ("&&", "--", "~~")
_PLAIN_ASCII_CONTROLS: Final = frozenset("\t\n\x0b\x0c\r")
_WHITESPACE_CONTROLS: Final = frozenset("\t\n\x0c\r")
_ESCAPED_WHITESPACE_CONTROL: Final = r"(?<!\\)(?:\\\\)*\\[\t\n\x0c\r]"


def literal_pattern_value(pattern: str) -> str | None:
    """Return the string a pattern of plain characters and escaped regex metacharacters only searches for."""
    if _REGEX_META_CHARACTERS.isdisjoint(pattern):
        return pattern
    if _compiled(_LITERAL_PATTERN).fullmatch(pattern) is None:
        return None
    return re.sub(r"\\(.)", r"\1", pattern)


@final
@record
class _Structure:
    """What a scan of a pattern's groups, classes and escapes (the Rust grammar) finds."""

    top_level_alternation: bool
    global_flags: tuple[int, ...]
    group_names: frozenset[str]
    read_alike: bool


def _escape_end(pattern: str, position: int) -> tuple[int, bool]:
    """Return where the escape at ``position`` ends, and whether Python's ``re`` reads it as Rust does."""
    letter = pattern[position + 1 : position + 2]
    if letter in _BRACED_ESCAPE_LETTERS and pattern.startswith("{", position + 2):
        return (pattern.find("}", position) + 1 or len(pattern)), False
    return position + 2, letter not in _PYTHON_ESCAPE_DIFFERENCES


def _class_end(pattern: str, position: int) -> tuple[int, bool]:
    """Return where the character class opened at ``position`` ends, and whether Python reads it as Rust does.

    Python reads nested and POSIX classes and the set operations ``&&``, ``--`` and ``~~`` as plain characters.
    """
    position += 1 + pattern.startswith("^", position + 1)
    position += pattern.startswith("]", position)
    depth = 1
    alike = True
    while position < len(pattern) and depth:
        if pattern[position] == "\\":
            position, escape_alike = _escape_end(pattern, position)
            alike &= escape_alike
            continue
        if pattern.startswith(_CLASS_SET_OPERATIONS, position):
            alike = False
            position += 2
            continue
        if pattern[position] == "[":
            alike = False
            depth += 1
        elif pattern[position] == "]":
            depth -= 1
        position += 1
    return position, alike


def _structure(pattern: str) -> _Structure:
    """Scan a pattern's top level, group names, global flag groups and the syntax Python reads differently.

    Python reads ``(?<name>...)`` and the flags ``U`` and ``R`` not at all, group names that are not identifiers
    not as names, and a counted repetition with whitespace (``a{ 2 }``) as literal text where Rust repeats.
    """
    alternation = False
    flags: list[int] = []
    names: set[str] = set()
    alike = True
    depth = 0
    position = 0
    while position < len(pattern):
        character = pattern[position]
        if character == "\\":
            position, escape_alike = _escape_end(pattern, position)
            alike &= escape_alike
            continue
        if character == "[":
            position, class_alike = _class_end(pattern, position)
            alike &= class_alike
            continue
        if character == "(":
            depth += 1
            if (name := _compiled(_GROUP_NAME).match(pattern, position)) is not None:
                names.add(name["name"])
                alike &= bool(name["python"]) and name["name"].isidentifier()
            elif (group := _compiled(_FLAG_GROUP).match(pattern, position)) is not None:
                alike &= _SHARED_FLAGS.issuperset(group["flags"])
                if group["end"] == ")":
                    flags.append(position)
        elif character == "{":
            alike &= (repetition := _compiled(_COUNTED_REPETITION).match(pattern, position)) is None or (
                _compiled(_PLAIN_REPETITION).fullmatch(repetition.group()) is not None
            )
        elif character == ")":
            depth -= 1
        elif character == "|" and not depth:
            alternation = True
        position += 1
    return _Structure(alternation, tuple(flags), frozenset(names), alike)


def _head(pattern: str) -> tuple[bool, str] | None:
    """Return whether every match of a pattern starts the string, and the literal every match starts with.

    None when the pattern has a top-level alternative, whose matches need not start alike.
    """
    if _structure(pattern).top_level_alternation:
        return None
    anchored = pattern.startswith(("^", "\\A"))
    position = 2 if pattern.startswith("\\A") else int(anchored)
    literal: list[str] = []
    while (character := _compiled(_HEAD_CHARACTER).match(pattern, position)) is not None and (
        pattern[character.end() : character.end() + 1] not in _QUANTIFIER_STARTS
    ):
        literal.append(character.group()[-1])
        position = character.end()
    return anchored, "".join(literal)


def _search(pattern: str, value: str, *, full: bool = False) -> bool | None:
    """Return whether Python's ``re`` finds a pattern in a string, or matches all of it; None if it cannot compile."""
    try:
        compiled = re.compile(pattern)
    except re.error:
        return None
    return (compiled.fullmatch(value) if full else compiled.search(value)) is not None


def _class_admits(pattern: str, character: str) -> bool:
    """Return whether a pattern that is one character class or class escape admits a printable ASCII character."""
    return (
        _compiled(_SINGLE_CLASS).fullmatch(pattern) is not None
        and character.isascii()
        and (character.isprintable() or character in _PLAIN_ASCII_CONTROLS)
        and _structure(pattern).read_alike
        and bool(_search(pattern, character, full=True))
    )


def pattern_implies(pattern: str, other: str) -> bool:
    r"""Return whether ``other`` matches wherever ``pattern`` matches, at the same position.

    It does when both are equal, or when every match of ``pattern`` starts with a literal that ``other`` (a literal
    prefix of it, or one character class or class escape admitting its first character) matches. ``other`` may
    start with ``^`` or ``\A`` only when ``pattern`` does.
    """
    if pattern == other:
        return True
    if (head := _head(pattern)) is None:
        return False
    anchored, literal = head
    body = other.removeprefix("\\A") if other.startswith("\\A") else other.removeprefix("^")
    if body != other and not anchored:
        return False
    if (other_literal := literal_pattern_value(body)) is not None:
        return literal.startswith(other_literal)
    return bool(literal) and _class_admits(body, literal[0])


def _reads_alike(pattern: str) -> bool:
    """Return whether every pydantic engine and Python from 3.10 on read a pattern alike.

    Rust and Python's ``re`` parse it (``is_portable_pattern``, no syntax that needs a later Python), Python reads
    every escape, group and class of it as Rust does, and a global flag group starts it if it has one.
    """
    if has_lookaround(pattern) or scan_regex_syntax(pattern) != (False, _PY_310):
        return False
    structure = _structure(pattern)
    return structure.read_alike and all(position == 0 for position in structure.global_flags)


def searches_alike(pattern: str) -> bool:
    r"""Return whether pydantic-core's default engine can find a pattern in strings in place of ``re.search``.

    It runs the pattern as written (``is_portable_pattern``), and every engine reads it alike (``_reads_alike``) or
    Python's ``re`` rejects it on every Python (``python_rejects``), so that ``re.search`` decides no string. The
    engines then differ only on a ``$`` before a final newline, which Python's ``re`` also matches there, and on the
    characters beyond ASCII that ``\s \w \b`` read otherwise (``pattern_admits``).
    """
    return is_portable_pattern(pattern) and (_reads_alike(pattern) or python_rejects(pattern))


def pattern_admits(pattern: str, value: str) -> bool | None:
    r"""Return whether a string meets a pattern, or None when no static rule certifies that every engine agrees.

    The pattern must read alike everywhere (``_reads_alike``), and a ``$`` is not decided on a string that ends with
    a newline (Python's ``$`` matches before it). A pattern Python cannot compile is never decided, nor is a string
    with non-ASCII characters against a pattern that uses ``\s \S \w \W \d \D \b \B``, which the engines define
    differently beyond ASCII. Under ``--untrusted-input`` pydantic-core's default engine searches the string
    (``PATTERN_SEARCH``); it decides no pattern that may pass its size limit (``may_exceed_size_limit``) and no lone
    surrogate in either, which that engine reads as U+FFFD.
    """
    if (
        not _reads_alike(pattern)
        or ("$" in pattern and value.endswith("\n"))
        or (not value.isascii() and _compiled(_NON_ASCII_CLASS_ESCAPE).search(pattern) is not None)
    ):
        return None
    if (search := PATTERN_SEARCH.get()) is None:
        return _search(pattern, value)
    if holds_lone_surrogate(pattern) or holds_lone_surrogate(value) or may_exceed_size_limit(pattern):
        return None
    return search(pattern, value)


def schema_pattern_finds(pattern: str, value: str, *, uncompiled: bool) -> bool:
    """Return whether the generated code finds a schema's pattern in a string, as ``re.search`` does.

    ``uncompiled`` answers for a pattern Python's ``re`` cannot compile. Under ``--untrusted-input``
    (``PATTERN_SEARCH``) only ``pattern_admits`` decides, and a string it leaves undecided counts as found, so the
    decision keeps what the generated code checks.
    """
    if PATTERN_SEARCH.get() is not None:
        return pattern_admits(pattern, value) is not False
    found = _search(pattern, value)
    return uncompiled if found is None else found


@final
@record
class PatternConjunction:
    """The pattern that a value meets exactly when it meets every pattern of the parts, and those it leaves out.

    ``untaken`` lists the patterns no single expression conjoins with the first (``conjoin_patterns``).
    """

    pattern: str
    untaken: tuple[str, ...] = ()


def pairwise_patterns(patterns: Sequence[str]) -> str:
    """Return the lookaheads ``(?=p1)(?=p2)`` of the patterns in order, nested pairwise; equal neighbours as one."""
    match patterns:
        case [pattern]:
            return pattern
        case [left, right]:
            return left if left == right else f"(?={left})(?={right})"
    result = patterns[0]
    for pattern in patterns[1:]:
        result = pairwise_patterns((result, pattern))
    return result


def lookahead_patterns(patterns: Sequence[str]) -> str:
    r"""Return the lookaheads of ``patterns`` as 0.86.0 wrote them, the output without --intersect-allof-keywords.

    Equal neighbours are one and pairs become ``(?=p1)(?=p2)``, nested pairwise; literal patterns none of which is a
    prefix of the longest get ``\A(?=[\s\S]*a)(?=[\s\S]*b)``. No check that the patterns read alike on every engine
    or conjoin into one expression (``conjoin_patterns`` does).
    """
    literals = [literal_pattern_value(pattern) for pattern in patterns]
    if all(literal is not None for literal in literals):
        longest = max((literal for literal in literals if literal is not None), key=str.__len__)
        if any(literal is not None and not longest.startswith(literal) for literal in literals):
            return r"\A" + "".join(rf"(?=[\s\S]*{pattern})" for pattern in dict.fromkeys(patterns))
    if len(patterns) <= 2:  # noqa: PLR2004
        return pairwise_patterns(patterns)
    result = patterns[0]
    for pattern in patterns[1:]:
        result = lookahead_patterns((result, pattern))
    return result


def _conjoinable(patterns: Sequence[str]) -> bool:
    """Return whether one expression conjoins patterns: each reads alike, sets no global flags and repeats no name."""
    names: set[str] = set()
    for pattern in patterns:
        structure = _structure(pattern)
        if not structure.read_alike or structure.global_flags or not names.isdisjoint(structure.group_names):
            return False
        names |= structure.group_names
    return True


def _meet_at_one_position(patterns: Sequence[str]) -> bool:
    """Return whether the lookaheads of distinct patterns meet wherever each pattern matches.

    They do when every pattern starts the string, or when one pattern implies the others (``pattern_implies``).
    """
    heads = [_head(pattern) for pattern in patterns]
    return all(head is not None and head[0] for head in heads) or any(
        all(pattern_implies(pattern, other) for other in patterns) for pattern in patterns
    )


def patterns_conjoin_on_every_engine(patterns: Sequence[str]) -> bool:
    """Return whether the conjunction of patterns runs alike on every engine: all are literal or all portable.

    A literal pattern (``literal_pattern_value``) conjoins with others as a search for its text; any other pattern
    has to run on the default engine of every supported pydantic (``is_portable_pattern``). The allOf value parts
    (``parser/_all_of_values.py:collect_all_of_value_parts``) and the pattern conjunction (``conjoin_patterns``)
    read it.
    """
    return all(literal_pattern_value(pattern) is not None for pattern in patterns) or all(
        map(is_portable_pattern, patterns)
    )


def conjoin_patterns(patterns: Sequence[str]) -> PatternConjunction:
    r"""Return the pattern a string meets exactly when it meets each of ``patterns``, searched as JSON Schema does.

    Equal patterns are one, and the lookaheads ``(?=p1)(?=p2)`` stay where they meet at one position
    (``_meet_at_one_position``). Other patterns get ``\A(?=[\s\S]*?(?:p1))(?=[\s\S]*?(?:p2))``, literal patterns
    ``\A(?=[\s\S]*a)(?=[\s\S]*b)``. Patterns no single expression conjoins (``_conjoinable``), or that do not run
    on every engine (``patterns_conjoin_on_every_engine``), keep the first, listing the others as untaken.
    """
    distinct = list(dict.fromkeys(patterns))
    literal = all(literal_pattern_value(pattern) is not None for pattern in distinct)
    if not (patterns_conjoin_on_every_engine(distinct) and (literal or _conjoinable(distinct))):
        return PatternConjunction(patterns[0], tuple(pattern for pattern in distinct if pattern != patterns[0]))
    if _meet_at_one_position(distinct):
        return PatternConjunction(pairwise_patterns(patterns))
    search = r"(?=[\s\S]*{})" if literal else r"(?=[\s\S]*?(?:{}))"
    return PatternConjunction(r"\A" + "".join(search.format(pattern) for pattern in distinct))
