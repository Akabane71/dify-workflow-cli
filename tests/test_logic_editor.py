"""Workflows built with the editor get the same logic checks as files loaded from YAML."""

from __future__ import annotations

import pytest

from dify_workflow.editor import add_edge, add_node, update_node
from dify_workflow.io import load_workflow_from_string, workflow_to_string
from dify_workflow.logic_checks import validate_logic
from dify_workflow.models import DifyDSL, NodeType


def _edited_workflow(code: str, tool_selector: list[str]) -> DifyDSL:
    """start -> code (declares "answer") -> tool, as built by the edit commands."""
    dsl = DifyDSL()
    add_node(dsl, NodeType.START, node_id="start")
    add_node(dsl, NodeType.CODE, node_id="code")
    update_node(dsl, "code", {
        "code": code, "variables": [], "outputs": {"answer": {"type": "string", "children": None}},
    })
    add_node(dsl, NodeType.TOOL, node_id="tool", data_overrides={
        "tool_parameters": {"text": {"type": "variable", "value": tool_selector}},
    })
    add_edge(dsl, "start", "code")
    add_edge(dsl, "code", "tool")
    return dsl


@pytest.mark.parametrize("code, selector, expected", [
    ("def main():\n    return {'answer': 'x'}", ["code", "answer"], []),
    ("def main():\n    return {'answer': 'x'}", ["code", "result"], [("tool", "tool_parameters.text.value")]),
    ("def main():\n    return {'other': 'x'}", ["code", "answer"], [("code", "code"), ("code", "outputs")]),
])
def test_same_findings_before_and_after_saving(code, selector, expected):
    edited = _edited_workflow(code, selector)
    reloaded = load_workflow_from_string(workflow_to_string(edited))
    for dsl in (edited, reloaded):
        assert sorted((issue.node_id, issue.field) for issue in validate_logic(dsl)) == expected
