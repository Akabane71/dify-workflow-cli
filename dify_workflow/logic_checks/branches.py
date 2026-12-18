"""Which branches (source handles) does a node offer?"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..models import Node, NodeType
from ..node_data_validator import _get_field

DEFAULT_HANDLE = "source"
ELSE_HANDLE = "false"
FAIL_HANDLE = "fail-branch"
TIMEOUT_HANDLE = "__timeout"


@dataclass(frozen=True)
class Branch:
    """One outgoing handle of a branch node."""
    handle: str
    label: str

    def describe(self) -> str:
        return f"'{self.handle}' ({self.label})"


def has_fail_branch(node: Node) -> bool:
    return _get_field(node, "error_strategy") == FAIL_HANDLE


def node_branches(node: Node) -> list[Branch]:
    """Return the branches of a node, or an empty list if it does not branch."""
    builder = _BRANCH_BUILDERS.get(node.data.type)
    branches = builder(node) if builder else []
    if has_fail_branch(node):
        branches = branches or [Branch(DEFAULT_HANDLE, "success")]
        branches = [*branches, Branch(FAIL_HANDLE, "on failure")]
    return branches


def _if_else_branches(node: Node) -> list[Branch]:
    branches = [
        Branch(case.case_id, "IF" if index == 0 else f"ELIF {index}")
        for index, case in enumerate(node.data.cases or [])
    ]
    # Files without "cases" use the legacy format with a fixed "true" handle
    return [*(branches or [Branch("true", "IF")]), Branch(ELSE_HANDLE, "ELSE")]


def _classifier_branches(node: Node) -> list[Branch]:
    return [
        Branch(str(item["id"]), str(item.get("name") or "class"))
        for item in _dict_items(node, "classes") if item.get("id")
    ]


def _human_input_branches(node: Node) -> list[Branch]:
    actions = [
        Branch(str(item["id"]), str(item.get("title") or "action"))
        for item in _dict_items(node, "user_actions") if item.get("id")
    ]
    return [*actions, Branch(TIMEOUT_HANDLE, "on timeout")] if actions else []


def _dict_items(node: Node, field: str) -> list[dict[str, Any]]:
    items = _get_field(node, field, [])
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


_BRANCH_BUILDERS = {
    NodeType.IF_ELSE: _if_else_branches,
    NodeType.QUESTION_CLASSIFIER: _classifier_branches,
    NodeType.HUMAN_INPUT: _human_input_branches,
}
