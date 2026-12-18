"""Small builders for static logic check tests."""

from __future__ import annotations

from typing import Any

from dify_workflow.logic_checks.workflow_graph import WorkflowGraph
from dify_workflow.models import DifyDSL

START_INPUTS = [{"variable": "query", "type": "paragraph"}, {"variable": "amount", "type": "number"}]


def node(node_id: str, node_type: str, parent: str | None = None, **node_fields: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"id": node_id, "data": {"type": node_type, "title": node_id, **node_fields}}
    if parent:
        result["parentId"] = parent
    return result


def start(**node_fields: Any) -> dict[str, Any]:
    return node("start", "start", **{"variables": START_INPUTS, **node_fields})


def template(node_id: str, *selectors: list[str], parent: str | None = None, **node_fields: Any) -> dict[str, Any]:
    """A template node (one string output: ``output``) that reads the given variables."""
    variables = [{"variable": f"v{i}", "value_selector": s} for i, s in enumerate(selectors)]
    return node(node_id, "template-transform", parent, template="text", variables=variables, **node_fields)


def condition(selector: list[str], operator: str = "is", value: str = "x") -> dict[str, Any]:
    return {"variable_selector": selector, "comparison_operator": operator, "value": value}


def if_else(node_id: str, *conditions: dict[str, Any], parent: str | None = None) -> dict[str, Any]:
    """An if-else node with the branches ``true`` and ``false``."""
    conditions = conditions or (condition(["start", "query"]),)
    return node(node_id, "if-else", parent, cases=[
        {"case_id": "true", "logical_operator": "and", "conditions": list(conditions)},
    ])


def end(*selectors: list[str]) -> dict[str, Any]:
    outputs = [{"variable": f"out{i}", "value_selector": s} for i, s in enumerate(selectors)]
    return node("end", "end", outputs=outputs)


def loop(*break_selectors: list[str], **node_fields: Any) -> list[dict[str, Any]]:
    """A loop node with the string variable ``state``, plus its start node."""
    return [
        node("loop", "loop", loop_count=3, start_node_id="loopstart", loop_variables=[
            {"label": "state", "var_type": "string", "value_type": "constant", "value": ""},
        ], break_conditions=[condition(s, "is", "done") for s in break_selectors], **node_fields),
        node("loopstart", "loop-start", "loop"),
    ]


def assigner(
    node_id: str, target: list[str], parent: str | None = None, operation: str = "over-write",
) -> dict[str, Any]:
    return node(node_id, "assigner", parent, version="2", items=[{
        "variable_selector": target, "input_type": "variable",
        "operation": operation, "value": ["start", "query"],
    }])


def build_dsl(nodes: list[dict[str, Any]], edges: list[str], **workflow: Any) -> DifyDSL:
    """Build a workflow. Edges are written as ``"a > b"`` or ``"a:handle > b"``."""
    parsed_edges = []
    for text in edges:
        source, target = (part.strip() for part in text.split(">"))
        source, _, handle = source.partition(":")
        parsed_edges.append({"source": source, "target": target, "sourceHandle": handle or "source"})
    return DifyDSL.model_validate({
        "app": {"name": "test", "mode": "workflow"},
        "workflow": {"graph": {"nodes": nodes, "edges": parsed_edges}, **workflow},
    })


def build_graph(nodes: list[dict[str, Any]], edges: list[str], **workflow: Any) -> WorkflowGraph:
    return WorkflowGraph(build_dsl(nodes, edges, **workflow))
