"""Explore which nodes can run together, following Dify's branch semantics.

A node runs when at least one incoming edge is followed. A branch node follows the
edges of exactly one handle, every other node follows all of its edges.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..models import NodeType
from .branches import node_branches
from .workflow_graph import ScopeId, WorkflowGraph

# Runs that behave the same from here on are merged, so this is rarely reached
_MAX_STATES = 5000

# (activated nodes that have not run yet, whether the value has been delivered)
_State = tuple[frozenset[str], bool]
# (node ID, handle it leaves through or None) -> does this provide the value?
Delivery = Callable[[str, str | None], bool]


@dataclass
class RunCoverage:
    """Which nodes can run with or without a value having been provided before."""
    with_value: set[str] = field(default_factory=set)
    without_value: set[str] = field(default_factory=set)
    can_finish_without: bool = False


def simulate_runs(graph: WorkflowGraph, scope: ScopeId, delivers: Delivery) -> RunCoverage | None:
    """Enumerate all branch choices of a scope.

    Coverage follows the topological order: a node that runs in parallel to the provider
    of the value, but comes first in that order, counts as "without".

    Returns None if the scope has a cycle or too many different runs.
    """
    order = graph.topological_order(scope)
    if order is None:
        return None

    coverage = RunCoverage()
    states: set[_State] = {(frozenset({entry}), False) for entry in graph.entry_ids(scope)}
    for node_id in order:
        exits = _exits(graph, node_id)
        next_states: set[_State] = set()
        for active, delivered in states:
            if node_id not in active:
                next_states.add((active, delivered))
                continue
            (coverage.with_value if delivered else coverage.without_value).add(node_id)
            if graph.nodes[node_id].data.type == NodeType.LOOP_END:
                continue  # leaves the loop at once
            for handle, targets in exits:
                delivered_now = delivered or delivers(node_id, handle)
                next_states.add(((active - {node_id}) | targets, delivered_now))
        if len(next_states) > _MAX_STATES:
            return None
        states = next_states
    coverage.can_finish_without = any(not delivered for _, delivered in states)
    return coverage


def _exits(graph: WorkflowGraph, node_id: str) -> list[tuple[str | None, frozenset[str]]]:
    """Return (handle, next nodes) for every way to leave a node."""
    scope = graph.nodes[node_id].parentId
    edges = [e for e in graph.outgoing.get(node_id, []) if graph.nodes[e.target].parentId == scope]
    branches = node_branches(graph.nodes[node_id])
    if not branches:
        return [(None, frozenset(e.target for e in edges))]
    return [
        (branch.handle, frozenset(e.target for e in edges if e.sourceHandle == branch.handle))
        for branch in branches
    ]
