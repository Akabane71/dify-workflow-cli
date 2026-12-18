"""Graph checks for loop / iteration containers."""

from __future__ import annotations

from .containers import (
    CHILD_Z_INDEX,
    CONTAINER_START_TYPES,
    CONTAINER_Z_INDEX,
    child_nodes,
    container_flags,
    container_map,
    edge_container,
    find_start_node,
)
from .models import DifyDSL, Node
from .node_data_validator import NodeDataError

_LAYOUT_HINT = "Run 'dify-workflow layout' to repair it."


def validate_containers(dsl: DifyDSL) -> list[NodeDataError]:
    """Check container structure, child metadata and edge visibility."""
    containers = container_map(dsl)
    errors = _check_parents(dsl, containers)
    for container in containers.values():
        errors.extend(_check_start_node(dsl, container))
        for child in child_nodes(dsl, container.id):
            errors.extend(_check_child_metadata(child, container))
            errors.extend(_check_child_bounds(child, container))
    errors.extend(_check_edges(dsl, containers))
    return errors


def _check_parents(dsl: DifyDSL, containers: dict[str, Node]) -> list[NodeDataError]:
    return [
        NodeDataError(
            "error", f"parentId '{node.parentId}' is not a loop or iteration node",
            node.id, "parentId",
        )
        for node in dsl.workflow.graph.nodes
        if node.parentId and node.parentId not in containers
    ]


def _check_start_node(dsl: DifyDSL, container: Node) -> list[NodeDataError]:
    start_node = find_start_node(dsl, container)
    if start_node and getattr(container.data, "start_node_id", None) == start_node.id:
        return []
    kind = container.data.type.value
    return [NodeDataError(
        "error",
        f"{kind} node has no valid '{kind}-start' child referenced by start_node_id. {_LAYOUT_HINT}",
        container.id, "start_node_id",
    )]


def _check_child_metadata(child: Node, container: Node) -> list[NodeDataError]:
    if child.data.type in CONTAINER_START_TYPES:
        return []
    missing = [
        name for name, value in container_flags(container).items()
        if value and getattr(child.data, name, None) != value
    ]
    if not missing:
        return []
    return [NodeDataError(
        "warning",
        f"Node inside '{container.id}' has missing or wrong {', '.join(missing)}. {_LAYOUT_HINT}",
        child.id, missing[0],
    )]


def _check_child_bounds(child: Node, container: Node) -> list[NodeDataError]:
    x, y = child.position.x, child.position.y
    if (
        x >= 0 and y >= 0
        and x + child.width <= container.width
        and y + child.height <= container.height
    ):
        return []
    return [NodeDataError(
        "warning",
        f"Node is drawn outside its container '{container.id}'. {_LAYOUT_HINT}",
        child.id, "position",
    )]


def _check_edges(dsl: DifyDSL, containers: dict[str, Node]) -> list[NodeDataError]:
    errors: list[NodeDataError] = []
    nodes = {n.id: n for n in dsl.workflow.graph.nodes}
    for edge in dsl.workflow.graph.edges:
        source, target = nodes.get(edge.source), nodes.get(edge.target)
        if source is None or target is None:
            continue  # reported by the generic edge checks
        if source.parentId != target.parentId:
            errors.append(NodeDataError(
                "error",
                f"Edge '{edge.id}' crosses a container boundary. Connect the container node "
                f"itself instead of its children.",
                source.id, "edges",
            ))
        elif edge_container(edge, nodes, containers) and edge.zIndex <= CONTAINER_Z_INDEX:
            errors.append(NodeDataError(
                "warning",
                f"Edge '{edge.id}' is hidden behind container '{source.parentId}' "
                f"(zIndex {edge.zIndex}, expected {CHILD_Z_INDEX}). {_LAYOUT_HINT}",
                source.id, "zIndex",
            ))
    return errors
