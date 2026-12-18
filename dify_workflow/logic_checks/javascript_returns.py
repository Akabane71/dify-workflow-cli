"""Work out which fields a JavaScript code node returns.

There is no JavaScript parser in the standard library, so only the common case is
handled: code with exactly one ``return``, which returns an object literal.
"""

from __future__ import annotations

import re

from .returned_fields import ReturnedFields

_TEXT_OR_COMMENT = re.compile(
    r"//[^\n]*|/\*.*?\*/"
    r"|'(?:\\.|[^'\\\n])*'"
    r'|"(?:\\.|[^"\\\n])*"'
    r"|`(?:\\.|[^`\\])*`",
    re.DOTALL,
)
_RETURN = re.compile(r"\breturn\b")
_RETURN_OBJECT = re.compile(r"\breturn\s*\(?\s*\{")
_PLAIN_KEY = re.compile(r"\s*(?:async\s+)?([A-Za-z_$][\w$]*)\s*(?:[:(]|$)")
_QUOTED_KEY = re.compile(r"""\s*(['"])(.*?)\1\s*:""")


def javascript_returns(code: str) -> list[ReturnedFields]:
    """Return the fields of the only ``return``, or nothing if it is unclear."""
    masked = _TEXT_OR_COMMENT.sub(_mask, code)
    statement = _RETURN_OBJECT.search(masked)
    if statement is None or len(_RETURN.findall(masked)) != 1 or re.search(r"['\"`]", masked):
        return []
    keys = _object_keys(code, masked, statement.end())
    if keys is None:
        return []
    return [ReturnedFields(code.count("\n", 0, statement.start()) + 1, keys, keys)]


def _mask(match: re.Match[str]) -> str:
    """Blank out comments and replace quoted text, keeping all offsets."""
    text = match.group()
    filler = " " if text.startswith("/") else "~"
    return "".join("\n" if char == "\n" else filler for char in text)


def _object_keys(code: str, masked: str, start: int) -> frozenset[str] | None:
    keys: set[str] = set()
    for begin, end in _property_ranges(masked, start) or [(start, start)]:
        if not masked[begin:end].strip():
            continue  # empty object or trailing comma
        quoted = _QUOTED_KEY.match(code[begin:end]) if masked[begin:end].lstrip().startswith("~") else None
        plain = _PLAIN_KEY.match(masked[begin:end])
        if quoted:
            keys.add(quoted.group(2))
        elif plain:
            keys.add(plain.group(1))
        else:
            return None  # spread, computed key or something else
    return frozenset(keys)


def _property_ranges(masked: str, start: int) -> list[tuple[int, int]]:
    """Split the object literal that opens before ``start`` at its top-level commas."""
    ranges: list[tuple[int, int]] = []
    depth, begin = 1, start
    for position in range(start, len(masked)):
        char = masked[position]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        if depth == 0 or (char == "," and depth == 1):
            ranges.append((begin, position))
            begin = position + 1
        if depth == 0:
            break
    return ranges
