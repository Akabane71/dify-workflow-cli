"""Read-only graph index shared by the static logic rules."""

from __future__ import annotations

from collections import defaultdict
from functools import cached_property

from ..containers import CONTAINER_START_TYPES
from ..models import DifyDSL, Edge, Node, NodeType

ENTRY_NODE_TYPES = frozenset({
    NodeType.START,
    NodeType.DATASOURCE,
    NodeType.TRIGGER_WEBHOOK,
    NodeType.TRIGGER_SCHEDULE,
    NodeType.TRIGGER_PLUGIN,
})

# None is the top level; otherwise the ID of a loop / iteration node
ScopeId = str | None


class WorkflowGraph:
    """Nodes, edges and container nesting of one workflow.

    Dify runs the children of a loop / iteration as a graph of their own, so
    control flow is always analysed within one scope.
    """

    def __init__(self, dsl: DifyDSL) -> None:
        self.dsl = dsl
        self.nodes: dict[str, Node] = {n.id: n for n in dsl.workflow.graph.nodes}
        self.outgoing: dict[str, list[Edge]] = defaultdict(list)
        self._children: dict[ScopeId, list[Node]] = defaultdict(list)
        for node in self.nodes.values():
            self._children[node.parentId].append(node)
        for edge in dsl.workflow.graph.edges:
            if edge.source in self.nodes and edge.target in self.nodes:
                self.outgoing[edge.source].append(edge)

    @property
    def edges(self) -> list[Edge]:
        """Edges whose both ends exist; others are reported by the edge checks."""
        return [edge for edges in self.outgoing.values() for edge in edges]

    def children(self, scope: ScopeId) -> list[Node]:
        return self._children.get(scope, [])

    def descendants(self, container_id: str) -> list[Node]:
        """Return all nodes inside a container, including nested ones."""
        return [n for n in self.nodes.values() if container_id in self.enclosing_scopes(n.id)]

    def enclosing_scopes(self, node_id: str) -> list[ScopeId]:
        """Return the scopes around a node, from the innermost to the top level."""
        scopes: list[ScopeId] = []
        parent_id = self.nodes[node_id].parentId
        while parent_id in self.nodes and parent_id not in scopes:
            scopes.append(parent_id)
            parent_id = self.nodes[parent_id].parentId
        return [*scopes, None]

    def lift_to_scope(self, node_id: str, scope: ScopeId) -> str | None:
        """Return the node itself or its enclosing container that sits in ``scope``."""
        scopes = self.enclosing_scopes(node_id)
        if scope not in scopes:
            return None
        depth = scopes.index(scope)
        return node_id if depth == 0 else scopes[depth - 1]

    def entry_ids(self, scope: ScopeId) -> list[str]:
        """Return the nodes where a run of the scope can begin."""
        entry_types = ENTRY_NODE_TYPES if scope is None else CONTAINER_START_TYPES
        return [n.id for n in self.children(scope) if n.data.type in entry_types]

    @cached_property
    def _predecessors(self) -> dict[str, set[str]]:
        predecessors: dict[str, set[str]] = {node_id: set() for node_id in self.nodes}
        for edge in self.edges:
            predecessors[edge.target].add(edge.source)
        return predecessors

    def ancestors(self, node_id: str) -> set[str]:
        """Return all nodes with a path to ``node_id`` (containers not expanded)."""
        found: set[str] = set()
        pending = list(self._predecessors[node_id])
        while pending:
            current = pending.pop()
            if current not in found:
                found.add(current)
                pending.extend(self._predecessors[current])
        return found

    def topological_order(self, scope: ScopeId) -> list[str] | None:
        """Return the node IDs of a scope in execution order, or None on a cycle."""
        node_ids = {n.id for n in self.children(scope)}
        waiting = {nid: len(self._predecessors[nid] & node_ids) for nid in node_ids}
        ready = [n.id for n in self.children(scope) if waiting[n.id] == 0]
        order: list[str] = []
        while ready:
            current = ready.pop()
            order.append(current)
            for target in dict.fromkeys(e.target for e in self.outgoing.get(current, [])):
                if target not in node_ids:
                    continue
                waiting[target] -= 1
                if waiting[target] == 0:
                    ready.append(target)
        return order if len(order) == len(node_ids) else None
