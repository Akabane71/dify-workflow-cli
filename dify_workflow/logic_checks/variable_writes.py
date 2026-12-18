"""Find the variables written by assigner nodes."""

from __future__ import annotations

from ..models import Node, NodeType
from ..node_data_validator import _get_field

Selector = tuple[str, ...]


def written_variables(node: Node) -> list[Selector] | None:
    """Return the variables an assigner writes, or None if a target is missing."""
    if node.data.type != NodeType.VARIABLE_ASSIGNER:
        return []
    items = _get_field(node, "items", [])
    if isinstance(items, list) and items:
        targets = [item.get("variable_selector") if isinstance(item, dict) else None for item in items]
    else:  # version 1 of the assigner writes a single variable
        targets = [_get_field(node, "assigned_variable_selector")]
    if not all(isinstance(target, list) and len(target) >= 2 for target in targets):
        return None
    return [tuple(str(part) for part in target[:2]) for target in targets]
