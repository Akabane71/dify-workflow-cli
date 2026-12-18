"""Checks for the conditions of if-else nodes and loop nodes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from .checklist_validator import ChecklistError, _is_selector_empty
from .models import Node

# Operators that do not compare with a value
_VALUELESS_OPERATORS = frozenset({
    "is empty", "is not empty", "empty", "not empty",
    "is-empty", "is-not-empty", "null", "not null",
    "is null", "is not null", "exists", "not exists",
})


def check_condition(node: Node, condition: Any, label: str, path: str) -> list[ChecklistError]:
    """A condition needs a variable, an operator and, for most operators, a value."""
    fields = condition.model_dump() if isinstance(condition, BaseModel) else condition
    if not isinstance(fields, dict):
        fields = {}

    missing: list[tuple[str, str]] = []
    if _is_selector_empty(fields.get("variable_selector")):
        missing.append(("variable", "variable_selector"))
    if not fields.get("comparison_operator"):
        missing.append(("operator", "comparison_operator"))
    elif _is_value_missing(fields):
        missing.append(("value", "value"))
    return [
        ChecklistError("error", f"{label} {name} required", node.id, node.data.title, f"{path}.{field}")
        for name, field in missing
    ]


def _is_value_missing(condition: dict[str, Any]) -> bool:
    if str(condition.get("comparison_operator")).lower() in _VALUELESS_OPERATORS:
        return False
    # Conditions on files compare attributes such as the file type instead of a value
    attributes = condition.get("sub_variable_condition")
    if isinstance(attributes, dict):
        return any(
            not isinstance(item, dict) or not item.get("comparison_operator") or _is_value_missing(item)
            for item in attributes.get("conditions") or []
        )
    # False is a value: it is what a boolean is compared with
    return condition.get("value") in (None, "", [])
