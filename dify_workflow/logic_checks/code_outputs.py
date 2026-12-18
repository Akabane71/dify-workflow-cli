"""Rule: a code node must return exactly the outputs it declares."""

from __future__ import annotations

from collections.abc import Iterable

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from .javascript_returns import javascript_returns
from .python_returns import python_returns
from .returned_fields import ReturnedFields
from .workflow_graph import WorkflowGraph


def check_code_outputs(graph: WorkflowGraph) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for node in graph.nodes.values():
        if node.data.type == NodeType.CODE and node.data.code:
            issues.extend(_check_code_node(node, node.data.code))
    return issues


def _check_code_node(node: Node, code: str) -> list[NodeDataError]:
    # JavaScript is matched with patterns instead of a parser, so it only warns
    is_javascript = node.data.code_language == "javascript"
    returns = javascript_returns(code) if is_javascript else python_returns(code)
    level = "warning" if is_javascript else "error"
    outputs = _get_field(node, "outputs")  # the editor stores them as an extra field
    declared = set(outputs) if isinstance(outputs, dict) else None

    issues: list[NodeDataError] = []
    for returned in returns:
        if returned.problem:
            issues.append(NodeDataError(level, f"Code line {returned.line}: {returned.problem}", node.id, "code"))
        elif declared is not None:
            issues.extend(_compare_fields(node, level, declared, returned))
    return issues


def _compare_fields(
    node: Node, level: str, declared: set[str], returned: ReturnedFields,
) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    if missing := declared - returned.possible:
        issues.append(NodeDataError(
            level,
            f"Code line {returned.line}: return does not contain declared output {_names(missing)}. "
            f"Add it to the returned object or remove it from outputs.",
            node.id, "code",
        ))
    if undeclared := returned.always - declared:
        issues.append(NodeDataError(
            level,
            f"Code line {returned.line}: returned field {_names(undeclared)} is not declared in outputs; "
            f"Dify rejects undeclared fields. Declare it or stop returning it.",
            node.id, "outputs",
        ))
    return issues


def _names(names: Iterable[str]) -> str:
    return ", ".join(f"'{name}'" for name in sorted(names))
