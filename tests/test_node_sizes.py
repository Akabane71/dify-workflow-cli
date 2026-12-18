"""Height estimates compared with heights measured on the Dify 1.13.3 canvas."""

from __future__ import annotations

from itertools import combinations

import pytest

from dify_workflow.editor import add_edge, add_node
from dify_workflow.layout import auto_layout
from dify_workflow.models import DifyDSL, Node, NodeData
from dify_workflow.node_sizes import estimate_height

CONDITION = {"variable_selector": ["start", "v"], "comparison_operator": "contains", "value": "x"}
TOLERANCE = 10


def _cases(cases: int, conditions: int) -> dict:
    return {"cases": [
        {"id": str(i), "case_id": str(i), "conditions": [CONDITION] * conditions} for i in range(cases)
    ]}


def _human_input(actions: int, methods: int) -> dict:
    return {
        "user_actions": [{"id": f"a{i}", "title": "x"} for i in range(actions)],
        "delivery_methods": [{"type": "webapp"}] * methods,
    }


def _assigner_items(count: int) -> list[dict]:
    return [
        {"variable_selector": ["loop", "v"], "input_type": "constant", "operation": "over-write", "value": "x"}
    ] * count


@pytest.mark.parametrize(("node_type", "data", "measured"), [
    ("start", {"variables": [{"variable": f"v{i}"} for i in range(8)]}, 290),
    ("end", {"outputs": [{"variable": "o"}] * 3}, 140),
    ("end", {"outputs": [{"variable": "o"}] * 8}, 272),
    ("assigner", {"items": _assigner_items(3)}, 135),
    ("assigner", {"items": _assigner_items(8)}, 265),
    ("variable-aggregator", {"variables": [["start", "v"]] * 8}, 292),
    ("question-classifier", {"classes": [{"id": str(i)} for i in range(3)]}, 207),
    ("question-classifier", {"classes": [{"id": str(i)} for i in range(8)]}, 397),
    ("if-else", _cases(1, 8), 305),
    ("if-else", _cases(8, 1), 459),
    ("http-request", {}, 121),
    ("human-input", _human_input(1, 0), 109),
    ("human-input", _human_input(8, 2), 374),
])
def test_estimate_matches_dify(node_type, data, measured):
    node = Node(data=NodeData.model_validate({"type": node_type, **data}))
    assert measured <= estimate_height(node) <= measured + TOLERANCE


@pytest.mark.parametrize(("desc", "measured"), [
    ("This node cleans up the incoming text and then prepares it for the following steps of the workflow. " * 2, 159),
    ("这个节点负责清洗输入文本并为后续步骤准备数据，" * 5, 175),
])
def test_description_adds_height(desc, measured):
    node = Node(data=NodeData.model_validate({"type": "code", "desc": desc}))
    assert estimate_height(node) >= measured


@pytest.mark.parametrize("strategy", ["tree", "linear", "hierarchical", "vertical", "compact"])
def test_tall_nodes_do_not_overlap(strategy):
    dsl = DifyDSL()
    add_node(dsl, "start", node_id="start")
    add_node(dsl, "loop", node_id="loop")
    add_node(dsl, "assigner", node_id="tall", parent_id="loop", data_overrides={"items": _assigner_items(12)})
    for i in range(3):
        add_node(dsl, "if-else", node_id=f"if{i}", data_overrides=_cases(8, 1))
        add_edge(dsl, "start", f"if{i}")
    add_edge(dsl, "start", "loop")
    add_edge(dsl, "loopstart", "tall")
    auto_layout(dsl, strategy=strategy)

    nodes = {n.id: n for n in dsl.workflow.graph.nodes}
    assert nodes["tall"].position.y + estimate_height(nodes["tall"]) <= nodes["loop"].height
    for a, b in combinations([n for n in nodes.values() if not n.parentId], 2):
        assert (
            a.position.x + a.width <= b.position.x or b.position.x + b.width <= a.position.x
            or a.position.y + a.height <= b.position.y or b.position.y + b.height <= a.position.y
        ), f"{a.id} overlaps {b.id}"
