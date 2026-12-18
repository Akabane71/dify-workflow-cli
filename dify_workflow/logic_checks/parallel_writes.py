"""Rule: warn when parallel branches write the same variable."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from .branch_simulation import simulate_runs
from .variable_writes import Selector, written_variables
from .workflow_graph import WorkflowGraph


def check_parallel_writes(graph: WorkflowGraph) -> list[NodeDataError]:
    writers: dict[Selector, list[Node]] = defaultdict(list)
    for node in graph.nodes.values():
        for selector in dict.fromkeys(written_variables(node) or []):
            writers[selector].append(node)

    issues: list[NodeDataError] = []
    for selector, nodes in writers.items():
        issues.extend(_check_parallel_iterations(graph, selector, nodes))
        for first, second in combinations(nodes, 2):
            if _can_run_in_parallel(graph, first, second):
                issues.append(NodeDataError(
                    "warning",
                    f"Variable '{'.'.join(selector)}' is also written by '{first.id}' on a parallel branch, so "
                    f"the final value depends on which one finishes last. Run the writes one after "
                    f"another, or write to different variables and merge them afterwards.",
                    second.id, "variable_selector",
                ))
    return issues


def _check_parallel_iterations(
    graph: WorkflowGraph, selector: Selector, nodes: list[Node],
) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for node in nodes:
        for scope in graph.enclosing_scopes(node.id):
            if scope is None or scope == selector[0]:
                break  # the variable belongs to this container
            container = graph.nodes[scope]
            if container.data.type == NodeType.ITERATION and _get_field(container, "is_parallel") is True:
                issues.append(NodeDataError(
                    "warning",
                    f"Variable '{'.'.join(selector)}' is written inside parallel iteration '{scope}', so items "
                    f"overwrite each other. Set is_parallel: false, or use the iteration output instead.",
                    node.id, "variable_selector",
                ))
                break
    return issues


def _can_run_in_parallel(graph: WorkflowGraph, first: Node, second: Node) -> bool:
    second_scopes = graph.enclosing_scopes(second.id)
    scope = next(s for s in graph.enclosing_scopes(first.id) if s in second_scopes)
    first_id = graph.lift_to_scope(first.id, scope)
    second_id = graph.lift_to_scope(second.id, scope)
    if first_id in graph.ancestors(second_id) or second_id in graph.ancestors(first_id):
        return False
    # Nodes on exclusive branches never run together. Only the later one in execution
    # order can show up as "with value", so try both directions.
    for writer_id, other_id in ((first_id, second_id), (second_id, first_id)):
        coverage = simulate_runs(graph, scope, lambda node_id, _handle, writer=writer_id: node_id == writer)
        if coverage is not None and other_id in coverage.with_value:
            return True
    return False
