"""Loop / iteration container support.

Dify draws a container's children on top of the container itself, so child nodes
and the edges between them need container metadata and a raised ``zIndex``.
Without it the edges exist but are hidden behind the container.

Constants mirror Dify's ``web/app/components/workflow/constants.ts``.
"""

from __future__ import annotations

import math

from .models import DifyDSL, Edge, EdgeData, Node, NodeData, NodeType, Position

NODE_WIDTH = 244
NODE_HEIGHT = 90
CONTAINER_Z_INDEX = 1
CHILD_Z_INDEX = 1002
CONTAINER_MIN_WIDTH = 258
CONTAINER_MIN_HEIGHT = 152
CONTAINER_PADDING_RIGHT = 16
CONTAINER_PADDING_BOTTOM = 20
START_NODE_POSITION = (24.0, 68.0)
START_NODE_WIDTH = 44
START_NODE_HEIGHT = 48
CHILD_GAP = 60

# container type -> (start node data type, start node canvas type)
_START_NODE_KINDS: dict[NodeType, tuple[NodeType, str]] = {
    NodeType.LOOP: (NodeType.LOOP_START, "custom-loop-start"),
    NodeType.ITERATION: (NodeType.ITERATION_START, "custom-iteration-start"),
}
CONTAINER_TYPES = frozenset(_START_NODE_KINDS)
CONTAINER_START_TYPES = frozenset(kind[0] for kind in _START_NODE_KINDS.values())


# ── Queries ─────────────────────────────────────────────────────────────

def is_container(node: Node) -> bool:
    return node.data.type in CONTAINER_TYPES


def container_map(dsl: DifyDSL) -> dict[str, Node]:
    """Return container_id -> container node."""
    return {n.id: n for n in dsl.workflow.graph.nodes if is_container(n)}


def child_nodes(dsl: DifyDSL, container_id: str) -> list[Node]:
    return [n for n in dsl.workflow.graph.nodes if n.parentId == container_id]


def find_start_node(dsl: DifyDSL, container: Node) -> Node | None:
    """Return the container's built-in start node, preferring start_node_id."""
    start_type = _START_NODE_KINDS[container.data.type][0]
    candidates = [n for n in child_nodes(dsl, container.id) if n.data.type == start_type]
    start_node_id = getattr(container.data, "start_node_id", None)
    return next((n for n in candidates if n.id == start_node_id), next(iter(candidates), None))


def container_flags(container: Node | None) -> dict[str, bool | str]:
    """Metadata Dify stores on the data of child nodes and inner edges."""
    in_loop = container is not None and container.data.type == NodeType.LOOP
    in_iteration = container is not None and container.data.type == NodeType.ITERATION
    flags: dict[str, bool | str] = {"isInIteration": in_iteration, "isInLoop": in_loop}
    if container is not None:
        flags["loop_id" if in_loop else "iteration_id"] = container.id
    return flags


def edge_container(edge: Edge, nodes: dict[str, Node], containers: dict[str, Node]) -> Node | None:
    """Return the container holding both ends of an edge, if any."""
    source, target = nodes.get(edge.source), nodes.get(edge.target)
    if source is None or target is None or source.parentId != target.parentId:
        return None
    return containers.get(source.parentId or "")


def next_child_position(dsl: DifyDSL, container: Node) -> tuple[float, float]:
    """Return a free position to the right of the existing children."""
    right_edges = [n.position.x + n.width for n in child_nodes(dsl, container.id)]
    return max(right_edges, default=0.0) + CHILD_GAP, START_NODE_POSITION[1]


# ── Mutations ───────────────────────────────────────────────────────────

def ensure_start_node(dsl: DifyDSL, container: Node) -> Node:
    """Make sure the container has its start node and points to it."""
    start_node = find_start_node(dsl, container)
    if start_node is None:
        start_node = _build_start_node(container)
        dsl.workflow.graph.nodes.append(start_node)
    container.data.start_node_id = start_node.id
    container.zIndex = CONTAINER_Z_INDEX
    return start_node


def _build_start_node(container: Node) -> Node:
    start_type, canvas_type = _START_NODE_KINDS[container.data.type]
    in_loop = container.data.type == NodeType.LOOP
    start_node = Node(
        id=f"{container.id}start",
        type=canvas_type,
        parentId=container.id,
        zIndex=CHILD_Z_INDEX,
        width=START_NODE_WIDTH,
        height=START_NODE_HEIGHT,
        selectable=False,
        draggable=False,
        data=NodeData.model_validate({
            "type": start_type,
            "isInLoop" if in_loop else "isInIteration": True,
        }),
    )
    place_child(start_node, container, START_NODE_POSITION)
    return start_node


def attach_child(node: Node, container: Node) -> None:
    """Mark a node as a child of the container."""
    node.parentId = container.id
    node.zIndex = CHILD_Z_INDEX
    if node.data.type not in CONTAINER_START_TYPES:
        for name, value in container_flags(container).items():
            setattr(node.data, name, value)


def place_child(node: Node, container: Node, position: tuple[float, float]) -> None:
    """Set a child position. Dify stores it relative to the container."""
    x, y = position
    node.position = Position(x=x, y=y)
    origin = container.positionAbsolute or container.position
    node.positionAbsolute = Position(x=origin.x + x, y=origin.y + y)


def resize_container(dsl: DifyDSL, container: Node, *, shrink: bool = True) -> None:
    """Size the container to enclose its children (or only let it grow)."""
    children = child_nodes(dsl, container.id)
    width = max([n.position.x + n.width + CONTAINER_PADDING_RIGHT for n in children], default=0)
    height = max([n.position.y + n.height + CONTAINER_PADDING_BOTTOM for n in children], default=0)
    if not shrink:
        width, height = max(width, container.width), max(height, container.height)
    container.width = math.ceil(max(width, CONTAINER_MIN_WIDTH))
    container.height = math.ceil(max(height, CONTAINER_MIN_HEIGHT))
    # Dify renders containers from data.width / data.height
    container.data.width = container.width
    container.data.height = container.height


def apply_edge_container(edge: Edge, container: Node | None) -> None:
    """Set container metadata and zIndex on an edge."""
    edge.zIndex = CHILD_Z_INDEX if container else 0
    extras = edge.data.__pydantic_extra__ or {}
    extras.pop("loop_id", None)
    extras.pop("iteration_id", None)
    for name, value in container_flags(container).items():
        setattr(edge.data, name, value)


def sync_containers(dsl: DifyDSL) -> None:
    """Repair start nodes, child metadata and edge stacking of all containers."""
    containers = container_map(dsl)
    if not containers:
        return

    for container in containers.values():
        _repair_start_node(dsl, container)

    nodes = {n.id: n for n in dsl.workflow.graph.nodes}
    for node in nodes.values():
        container = containers.get(node.parentId or "")
        if container:
            attach_child(node, container)
    for edge in dsl.workflow.graph.edges:
        apply_edge_container(edge, edge_container(edge, nodes, containers))


def _repair_start_node(dsl: DifyDSL, container: Node) -> None:
    """Create a missing start node and connect it to the container's entry nodes."""
    if find_start_node(dsl, container):
        ensure_start_node(dsl, container)
        return

    children = child_nodes(dsl, container.id)
    declared_id = getattr(container.data, "start_node_id", None)
    targets = {e.target for e in dsl.workflow.graph.edges}
    entries = [n for n in children if n.id == declared_id] or [
        n for n in children if n.id not in targets
    ]
    start_node = ensure_start_node(dsl, container)
    for entry in entries:
        dsl.workflow.graph.edges.append(Edge(
            source=start_node.id,
            target=entry.id,
            data=EdgeData(sourceType=start_node.data.type, targetType=entry.data.type),
        ))
