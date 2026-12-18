"""Rule: the variables of a loop's break conditions must change inside the loop."""

from __future__ import annotations

from typing import Any

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from .variable_writes import Selector, written_variables
from .workflow_graph import WorkflowGraph


def check_loop_conditions(graph: WorkflowGraph) -> list[NodeDataError]:
    return [
        issue for node in graph.nodes.values() if node.data.type == NodeType.LOOP
        for issue in _check_loop(graph, node)
    ]


def _check_loop(graph: WorkflowGraph, loop: Node) -> list[NodeDataError]:
    selectors = _break_selectors(_get_field(loop, "break_conditions", []))
    inner_nodes = graph.descendants(loop.id)
    inner_ids = {node.id for node in inner_nodes}
    written: set[Selector] = set()
    for node in inner_nodes:
        targets = written_variables(node)
        if targets is None:
            return []  # incomplete assigner, reported by the node checks
        written.update(targets)

    fixed = {
        index: selector for index, selector in selectors.items()
        if selector[0] not in inner_ids and selector[:2] not in written
    }
    # If nothing can ever change, the loop stops at once or always runs to loop_count
    has_other_exit = any(node.data.type == NodeType.LOOP_END for node in inner_nodes)
    level = "error" if len(fixed) == len(selectors) and not has_other_exit else "warning"
    return [
        NodeDataError(
            level,
            f"Break condition depends on '{'.'.join(selector)}', but no node inside the loop updates it, so "
            f"the result never changes between rounds. {_fix_hint(loop, selector)}",
            loop.id, f"break_conditions[{index}].variable_selector",
        )
        for index, selector in fixed.items()
    ]


def _break_selectors(conditions: Any) -> dict[int, Selector]:
    if not isinstance(conditions, list):
        return {}
    return {
        index: tuple(str(part) for part in condition["variable_selector"])
        for index, condition in enumerate(conditions)
        if isinstance(condition, dict)
        and isinstance(condition.get("variable_selector"), list) and len(condition["variable_selector"]) >= 2
    }


def _fix_hint(loop: Node, selector: Selector) -> str:
    if selector[0] in (loop.id, "conversation"):
        return f"Add an assigner node inside '{loop.id}' that writes [{', '.join(selector[:2])}]."
    return "Use a loop variable or the output of a node inside the loop instead."
