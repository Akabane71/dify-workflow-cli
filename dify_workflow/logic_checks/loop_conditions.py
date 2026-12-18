"""Rule: the variables of a loop's break conditions must change inside the loop."""

from __future__ import annotations

from typing import Any

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from .variable_references import template_references
from .variable_writes import Selector, written_variables
from .workflow_graph import WorkflowGraph

# These operators ignore the comparison value
_VALUELESS_OPERATORS = frozenset({"empty", "not empty", "null", "not null", "exists", "not exists"})


def check_loop_conditions(graph: WorkflowGraph) -> list[NodeDataError]:
    return [
        issue for node in graph.nodes.values() if node.data.type == NodeType.LOOP
        for issue in _check_loop(graph, node)
    ]


def _check_loop(graph: WorkflowGraph, loop: Node) -> list[NodeDataError]:
    compared = _compared_variables(_get_field(loop, "break_conditions", []))
    inner_nodes = graph.descendants(loop.id)
    inner_ids = {node.id for node in inner_nodes}
    written: set[Selector] = set()
    for node in inner_nodes:
        targets = written_variables(node)
        if targets is None:
            return []  # incomplete assigner, reported by the node checks
        written.update(targets)

    fixed = {
        index: selectors for index, selectors in compared.items()
        if not any(selector[0] in inner_ids or selector[:2] in written for selector in selectors)
    }
    # If nothing can ever change, the loop stops at once or always runs to loop_count
    has_other_exit = any(node.data.type == NodeType.LOOP_END for node in inner_nodes)
    level = "error" if len(fixed) == len(compared) and not has_other_exit else "warning"
    return [
        NodeDataError(
            level,
            f"Break condition depends on {_names(selectors)}, but no node inside the loop updates it, so "
            f"the result never changes between rounds. {_fix_hint(loop, selectors[0])}",
            loop.id, f"break_conditions[{index}].variable_selector",
        )
        for index, selectors in fixed.items()
    ]


def _compared_variables(conditions: Any) -> dict[int, list[Selector]]:
    """Return the variables on both sides of each complete condition, the left one first."""
    compared: dict[int, list[Selector]] = {}
    for index, condition in enumerate(conditions if isinstance(conditions, list) else []):
        selector = condition.get("variable_selector") if isinstance(condition, dict) else None
        if not isinstance(selector, list) or len(selector) < 2:
            continue  # incomplete, reported by the checklist
        compared[index] = [tuple(str(part) for part in selector)]
        value = condition.get("value")
        # Dify fills in {{#node.variable#}} in the comparison value every round
        if isinstance(value, str) and str(condition.get("comparison_operator")) not in _VALUELESS_OPERATORS:
            compared[index].extend(reference.selector for reference in template_references(value, "value"))
    return compared


def _names(selectors: list[Selector]) -> str:
    return " and ".join(f"'{'.'.join(selector)}'" for selector in selectors)


def _fix_hint(loop: Node, selector: Selector) -> str:
    if selector[0] in (loop.id, "conversation"):
        return f"Add an assigner node inside '{loop.id}' that writes [{', '.join(selector[:2])}]."
    return "Use a loop variable or the output of a node inside the loop instead."
