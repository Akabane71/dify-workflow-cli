"""Rule: edges must leave from a real branch, and every branch should lead somewhere."""

from __future__ import annotations

from collections import Counter

from ..models import Edge, Node
from ..node_data_validator import NodeDataError
from .branches import DEFAULT_HANDLE, ELSE_HANDLE, FAIL_HANDLE, Branch, node_branches
from .workflow_graph import WorkflowGraph


def check_branch_edges(graph: WorkflowGraph) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for node in graph.nodes.values():
        edges = graph.outgoing.get(node.id, [])
        branches = node_branches(node)
        if not branches:
            issues.extend(_check_plain_handles(node, edges))
            continue
        issues.extend(_check_duplicate_handles(node, branches))
        issues.extend(_check_edge_handles(node, edges, branches))
        issues.extend(_check_unconnected(node, edges, branches))
    return issues


def _describe_edge(edge: Edge) -> str:
    return f"Edge '{edge.id}' ({edge.source} → {edge.target})"


def _check_plain_handles(node: Node, edges: list[Edge]) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for edge in edges:
        if edge.sourceHandle == FAIL_HANDLE:
            issues.append(NodeDataError(
                "error",
                f"{_describe_edge(edge)} uses sourceHandle '{FAIL_HANDLE}', but node '{node.id}' has no "
                f"error_strategy: {FAIL_HANDLE}, so the edge is always followed. Set error_strategy "
                f"on the node or use sourceHandle '{DEFAULT_HANDLE}'.",
                node.id, "sourceHandle",
            ))
        elif edge.sourceHandle != DEFAULT_HANDLE:
            issues.append(NodeDataError(
                "warning",
                f"{_describe_edge(edge)} uses sourceHandle '{edge.sourceHandle}', but a {node.data.type.value} "
                f"node only has '{DEFAULT_HANDLE}'. The edge is always followed and not drawn in Dify.",
                node.id, "sourceHandle",
            ))
    return issues


def _check_duplicate_handles(node: Node, branches: list[Branch]) -> list[NodeDataError]:
    counts = Counter(branch.handle for branch in branches)
    return [
        NodeDataError(
            "error",
            f"Branch ID '{handle}' is used by {count} branches of this node. Give each branch a unique ID "
            f"and update the sourceHandle of its edges.",
            node.id, "sourceHandle",
        )
        for handle, count in counts.items() if count > 1
    ]


def _check_edge_handles(node: Node, edges: list[Edge], branches: list[Branch]) -> list[NodeDataError]:
    handles = {branch.handle for branch in branches}
    valid_handles = ", ".join(branch.describe() for branch in branches)
    return [
        NodeDataError(
            "error",
            f"{_describe_edge(edge)} uses sourceHandle '{edge.sourceHandle}', which is not a branch of "
            f"node '{node.id}', so it is never followed. Valid values: {valid_handles}.",
            node.id, "sourceHandle",
        )
        for edge in edges if edge.sourceHandle not in handles
    ]


def _check_unconnected(node: Node, edges: list[Edge], branches: list[Branch]) -> list[NodeDataError]:
    connected = {edge.sourceHandle for edge in edges}
    # Inside a container an open ELSE simply ends the current round, e.g. "if done: break"
    ignored = {ELSE_HANDLE} if node.parentId else set()
    open_branches = [b.describe() for b in branches if b.handle not in connected | ignored]
    if not open_branches:
        return []
    return [NodeDataError(
        "warning",
        f"No next node for branch {', '.join(open_branches)}: the flow stops there without output. "
        f"Add an edge from node '{node.id}' with that sourceHandle.",
        node.id, "sourceHandle",
    )]
