"""L1 static logic checks: is the control flow and data flow reasonable?

These rules go beyond "can Dify import and start this file". Each rule lives in
its own module and returns ``NodeDataError`` items. Rules that cannot be certain
report warnings instead of errors.
"""

from __future__ import annotations

from collections.abc import Callable

from ..models import DifyDSL
from ..node_data_validator import NodeDataError
from .branch_edges import check_branch_edges
from .branch_variables import check_branch_variables
from .code_outputs import check_code_outputs
from .loop_conditions import check_loop_conditions
from .parallel_writes import check_parallel_writes
from .tool_references import check_tool_references
from .unused_variables import check_unused_variables
from .variable_usage import check_variable_usage
from .workflow_graph import WorkflowGraph

LogicRule = Callable[[WorkflowGraph], list[NodeDataError]]

_RULES: tuple[LogicRule, ...] = (
    check_branch_edges,
    check_tool_references,
    check_variable_usage,
    check_branch_variables,
    check_loop_conditions,
    check_code_outputs,
    check_unused_variables,
    check_parallel_writes,
)


def validate_logic(dsl: DifyDSL) -> list[NodeDataError]:
    """Run every static logic rule on a workflow."""
    graph = WorkflowGraph(dsl)
    return [issue for rule in _RULES for issue in rule(graph)]
