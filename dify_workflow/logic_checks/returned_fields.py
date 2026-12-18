"""Result type shared by the Python and JavaScript return analysis."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReturnedFields:
    """Fields of one ``return`` statement of ``main``."""
    line: int
    always: frozenset[str] = frozenset()     # fields that are certainly returned
    possible: frozenset[str] = frozenset()   # fields that may be returned
    problem: str = ""                        # set if this can never be a valid result
