"""Estimate how tall Dify renders a node, so that layouts do not overlap.

Dify computes node heights in the browser, where they grow with the node's
content. The numbers below were measured on the Dify 1.13.3 canvas.
"""

from __future__ import annotations

import math

from .containers import NODE_HEIGHT
from .models import Node, NodeType

# node type -> (list field, height with one entry, height per extra entry)
_LIST_HEIGHTS: dict[NodeType, tuple[str, int, int]] = {
    NodeType.START: ("variables", 108, 27),
    NodeType.END: ("outputs", 88, 27),
    NodeType.VARIABLE_ASSIGNER: ("items", 83, 26),
    NodeType.VARIABLE_AGGREGATOR: ("variables", 107, 27),
    NodeType.QUESTION_CLASSIFIER: ("classes", 131, 38),
}
_HTTP_REQUEST_HEIGHT = 121
_IF_ELSE_BASE_HEIGHT = 75
_IF_ELSE_CASE_HEIGHT = 22
_IF_ELSE_CONDITION_HEIGHT = 26
_HUMAN_INPUT_BASE_HEIGHT = 83
_HUMAN_INPUT_ACTION_HEIGHT = 26
_DELIVERY_TITLE_HEIGHT = 25
_DELIVERY_METHOD_HEIGHT = 29

_DESC_LINE_HEIGHT = 16
_DESC_PADDING = 12
_DESC_LINE_WIDTH = 210
_WIDE_CHAR_WIDTH = 12
_NARROW_CHAR_WIDTH = 7


def estimate_height(node: Node) -> int:
    """Return the estimated rendered height, or 0 if it is not content-dependent."""
    content_height = _content_height(node)
    desc_height = _desc_height(node.data.desc)
    if not content_height and not desc_height:
        return 0
    return max(content_height, NODE_HEIGHT) + desc_height


def _content_height(node: Node) -> int:
    node_type = node.data.type
    if node_type == NodeType.HTTP_REQUEST:
        return _HTTP_REQUEST_HEIGHT
    if node_type == NodeType.IF_ELSE:
        cases = node.data.cases or []
        conditions = sum(len(case.conditions) for case in cases)
        return (
            _IF_ELSE_BASE_HEIGHT
            + _IF_ELSE_CASE_HEIGHT * len(cases)
            + _IF_ELSE_CONDITION_HEIGHT * conditions
        )
    if node_type == NodeType.HUMAN_INPUT:
        methods = _count(node, "delivery_methods")
        return (
            _HUMAN_INPUT_BASE_HEIGHT
            + _HUMAN_INPUT_ACTION_HEIGHT * _count(node, "user_actions")
            + (_DELIVERY_TITLE_HEIGHT + _DELIVERY_METHOD_HEIGHT * methods if methods else 0)
        )
    if node_type in _LIST_HEIGHTS:
        field, first, extra = _LIST_HEIGHTS[node_type]
        count = _count(node, field)
        return first + extra * (count - 1) if count else 0
    return 0


def _count(node: Node, field: str) -> int:
    entries = getattr(node.data, field, None)
    return len(entries) if isinstance(entries, list) else 0


def _desc_height(desc: str) -> int:
    if not desc:
        return 0
    lines = sum(
        max(1, math.ceil(_text_width(line) / _DESC_LINE_WIDTH)) for line in desc.splitlines()
    )
    return _DESC_PADDING + _DESC_LINE_HEIGHT * lines


def _text_width(text: str) -> int:
    return sum(_NARROW_CHAR_WIDTH if char.isascii() else _WIDE_CHAR_WIDTH for char in text)
