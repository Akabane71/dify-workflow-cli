"""Container-aware layout: arranges loop / iteration children inside their parent.

Layout strategies assume every node has the same size. Each scope (the canvas, or
one container) is laid out on its own, innermost first, and the result is then
stretched to make room for oversized nodes such as containers.
"""

from __future__ import annotations

from collections.abc import Callable

from .containers import (
    CHILD_GAP,
    CONTAINER_START_TYPES,
    NODE_HEIGHT,
    NODE_WIDTH,
    START_NODE_POSITION,
    START_NODE_WIDTH,
    child_nodes,
    container_map,
    is_container,
    place_child,
    resize_container,
)
from .models import DifyDSL, Edge, Node, Position
from .node_sizes import estimate_height

Positions = dict[str, tuple[float, float]]
ScopeLayout = Callable[[list[Node], list[Edge]], Positions]

_CHILD_ORIGIN = (
    START_NODE_POSITION[0] + START_NODE_WIDTH + CHILD_GAP,
    START_NODE_POSITION[1],
)


def layout_with_containers(dsl: DifyDSL, compute: ScopeLayout) -> Positions:
    """Lay out the canvas and every container; returns node_id -> stored position.

    Child positions are relative to their container, as in Dify's DSL.
    """
    for node in dsl.workflow.graph.nodes:
        if not is_container(node):
            node.height = max(node.height, estimate_height(node))

    containers = container_map(dsl)
    top_level = [n for n in dsl.workflow.graph.nodes if n.parentId not in containers]

    relative: Positions = {}
    for node in top_level:
        if is_container(node):
            relative.update(_layout_container(dsl, node, compute))

    positions = _layout_scope(dsl, top_level, compute)
    for node in top_level:
        if node.id in positions:
            x, y = positions[node.id]
            node.position = Position(x=x, y=y)
            node.positionAbsolute = Position(x=x, y=y)
        if is_container(node):
            _update_absolute_positions(dsl, node)
    return positions | relative


def _layout_container(dsl: DifyDSL, container: Node, compute: ScopeLayout) -> Positions:
    """Lay out one container's children and fit the container around them."""
    children = child_nodes(dsl, container.id)
    nested: Positions = {}
    for child in children:
        if is_container(child):
            nested.update(_layout_container(dsl, child, compute))

    start_nodes = [n for n in children if n.data.type in CONTAINER_START_TYPES]
    body = [n for n in children if n.data.type not in CONTAINER_START_TYPES]
    positions = _move_to_origin(_layout_scope(dsl, body, compute), _CHILD_ORIGIN)
    positions.update({n.id: START_NODE_POSITION for n in start_nodes})

    for child in children:
        if child.id in positions:
            place_child(child, container, positions[child.id])
    resize_container(dsl, container)
    return positions | nested


def _layout_scope(dsl: DifyDSL, nodes: list[Node], compute: ScopeLayout) -> Positions:
    if not nodes:
        return {}
    node_ids = {n.id for n in nodes}
    edges = [
        e for e in dsl.workflow.graph.edges
        if e.source in node_ids and e.target in node_ids
    ]
    return _make_room(compute(nodes, edges), nodes)


def _make_room(positions: Positions, nodes: list[Node]) -> Positions:
    """Push nodes right / down past nodes larger than the default size."""
    extra_width: dict[float, float] = {}
    extra_height: dict[float, float] = {}
    for node in nodes:
        if node.id not in positions:
            continue
        x, y = positions[node.id]
        extra_width[x] = max(extra_width.get(x, 0), node.width - NODE_WIDTH)
        extra_height[y] = max(extra_height.get(y, 0), node.height - NODE_HEIGHT)

    return {
        node_id: (x + _extra_before(extra_width, x), y + _extra_before(extra_height, y))
        for node_id, (x, y) in positions.items()
    }


def _extra_before(extra: dict[float, float], coordinate: float) -> float:
    return sum(size for start, size in extra.items() if start < coordinate)


def _move_to_origin(positions: Positions, origin: tuple[float, float]) -> Positions:
    if not positions:
        return {}
    dx = origin[0] - min(x for x, _ in positions.values())
    dy = origin[1] - min(y for _, y in positions.values())
    return {node_id: (x + dx, y + dy) for node_id, (x, y) in positions.items()}


def _update_absolute_positions(dsl: DifyDSL, container: Node) -> None:
    for child in child_nodes(dsl, container.id):
        place_child(child, container, (child.position.x, child.position.y))
        if is_container(child):
            _update_absolute_positions(dsl, child)
