"""Rule: warn when a variable only exists on some of the paths that lead to its use."""

from __future__ import annotations

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError
from .branch_simulation import RunCoverage, simulate_runs
from .branches import FAIL_HANDLE, has_fail_branch
from .variable_references import VariableReference, node_references
from .workflow_graph import ENTRY_NODE_TYPES, ScopeId, WorkflowGraph

_ERROR_OUTPUTS = frozenset({"error_message", "error_type"})

# (producer ID, reads an error output). A node with a fail branch provides either its
# error outputs (on the fail branch) or its normal outputs, never both.
_Value = tuple[str, bool]


def check_branch_variables(graph: WorkflowGraph) -> list[NodeDataError]:
    checker = _BranchVariableChecker(graph)
    return [issue for node in graph.nodes.values() for issue in checker.check(node)]


class _BranchVariableChecker:
    def __init__(self, graph: WorkflowGraph) -> None:
        self._graph = graph
        self._coverage_cache: dict[tuple[ScopeId, frozenset[_Value]], RunCoverage | None] = {}

    def check(self, node: Node) -> list[NodeDataError]:
        # An aggregator picks the first variable that exists, so missing ones are fine
        if node.data.type == NodeType.VARIABLE_AGGREGATOR:
            return []
        references: dict[_Value, VariableReference] = {}
        for reference in node_references(node, self._graph.nodes):
            value = (reference.source, reference.selector[1] in _ERROR_OUTPUTS)
            if value not in references and self._is_checkable(node, value):
                references[value] = reference

        if node.data.type == NodeType.END and references:
            # An end node returns null for skipped branches, which is often intended.
            # It only looks wrong if a path exists where every one of them is missing.
            if not self._can_miss_all(node, frozenset(references)):
                return []
            return [self._warning(node, next(iter(references.values())))]
        return [
            self._warning(node, reference) for value, reference in references.items()
            if self._can_miss_all(node, frozenset({value}))
        ]

    def _is_checkable(self, node: Node, value: _Value) -> bool:
        producer = self._graph.nodes[value[0]]
        if producer.data.type in ENTRY_NODE_TYPES or (value[1] and not has_fail_branch(producer)):
            return False
        if producer.parentId == node.id:
            return True  # break condition or iteration output reads an inner node
        consumer_id = self._graph.lift_to_scope(node.id, producer.parentId)
        # Otherwise it is a variable of the own container, or reported as "not upstream"
        return consumer_id is not None and producer.id in self._graph.ancestors(consumer_id)

    def _can_miss_all(self, node: Node, values: frozenset[_Value]) -> bool:
        """Can the node run on a path where none of the values has been provided?"""
        scope = self._graph.nodes[next(iter(values))[0]].parentId
        key = (scope, values)
        if key not in self._coverage_cache:
            self._coverage_cache[key] = simulate_runs(
                self._graph, scope,
                lambda node_id, handle: (node_id, handle == FAIL_HANDLE) in values,
            )
        coverage = self._coverage_cache[key]
        if coverage is None:
            return False
        consumer_id = self._graph.lift_to_scope(node.id, scope)
        return coverage.can_finish_without if consumer_id is None else consumer_id in coverage.without_value

    def _warning(self, node: Node, reference: VariableReference) -> NodeDataError:
        title = self._graph.nodes[reference.source].data.title or reference.source
        return NodeDataError(
            "warning",
            f"Variable '{reference.name}' may not exist here: node '{node.id}' can also run on a path where "
            f"'{title}' ({reference.source}) is skipped or fails. Merge the branches with a "
            f"variable-aggregator, or use the variable only on its own branch.",
            node.id, reference.field,
        )
