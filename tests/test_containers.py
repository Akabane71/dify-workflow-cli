"""Loop / iteration container tests (regression tests for GitHub issue #2)."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest
from click.testing import CliRunner

from dify_workflow.checklist_validator import validate_checklist
from dify_workflow.cli import cli
from dify_workflow.editor import add_edge, add_node, get_node, remove_node
from dify_workflow.io import load_workflow, save_workflow
from dify_workflow.layout import auto_layout
from dify_workflow.models import DifyDSL, Node, NodeType
from dify_workflow.validator import validate_workflow

BROKEN_LOOP = Path(__file__).parent / "fixtures" / "workflow" / "broken_loop_workflow.yml"
HAND_WRITTEN = BROKEN_LOOP.with_name("handwritten_minimal_loop.yml")
STRATEGIES = ["tree", "linear", "hierarchical", "vertical", "compact"]
CHILD_Z_INDEX = 1002


@pytest.fixture
def broken_dsl() -> DifyDSL:
    return load_workflow(BROKEN_LOOP)


@pytest.fixture
def loop_dsl() -> DifyDSL:
    dsl = DifyDSL()
    add_node(dsl, NodeType.START, node_id="start")
    add_node(dsl, NodeType.LOOP, node_id="loop", data_overrides={
        "loop_variables": [
            {"id": "v1", "label": "num", "var_type": "number", "value_type": "constant", "value": "1"},
        ],
    })
    add_node(dsl, NodeType.VARIABLE_ASSIGNER, node_id="assign", parent_id="loop", data_overrides={
        "items": [{
            "variable_selector": ["loop", "num"], "input_type": "constant", "operation": "+=", "value": 1,
        }],
    })
    add_node(dsl, NodeType.END, node_id="end", data_overrides={
        "outputs": [{"variable": "total", "value_selector": ["loop", "num"]}],
    })
    add_edge(dsl, "start", "loop")
    add_edge(dsl, "loopstart", "assign")
    add_edge(dsl, "loop", "end")
    return dsl


def _overlaps(a: Node, b: Node) -> bool:
    return (
        a.position.x < b.position.x + b.width and b.position.x < a.position.x + a.width
        and a.position.y < b.position.y + b.height and b.position.y < a.position.y + a.height
    )


def _inner_edges(dsl: DifyDSL, container_id: str):
    child_ids = {n.id for n in dsl.workflow.graph.nodes if n.parentId == container_id}
    return [e for e in dsl.workflow.graph.edges if e.source in child_ids]


class TestLayout:
    @pytest.mark.parametrize("strategy", STRATEGIES)
    def test_children_fit_and_nothing_overlaps(self, broken_dsl, strategy):
        auto_layout(broken_dsl, strategy=strategy)
        nodes = broken_dsl.workflow.graph.nodes
        loop = get_node(broken_dsl, "debate_loop")

        for a, b in combinations(nodes, 2):
            if a.parentId == b.parentId:
                assert not _overlaps(a, b), f"{a.id} overlaps {b.id}"
        for child in (n for n in nodes if n.parentId == "debate_loop"):
            assert child.position.x >= 0 and child.position.y >= 0
            assert child.position.x + child.width <= loop.width
            assert child.position.y + child.height <= loop.height
            assert child.positionAbsolute.x == loop.position.x + child.position.x
            assert child.positionAbsolute.y == loop.position.y + child.position.y
        assert (loop.data.width, loop.data.height) == (loop.width, loop.height)

    def test_inner_edges_become_visible(self, broken_dsl):
        assert any(e.zIndex == 0 for e in _inner_edges(broken_dsl, "debate_loop"))
        auto_layout(broken_dsl, strategy="tree")

        inner = _inner_edges(broken_dsl, "debate_loop")
        assert inner
        for edge in inner:
            assert edge.zIndex == CHILD_Z_INDEX
            assert edge.data.isInLoop is True
            assert edge.data.loop_id == "debate_loop"
        outer = [e for e in broken_dsl.workflow.graph.edges if e not in inner]
        assert all(e.zIndex == 0 for e in outer)

    def test_is_idempotent(self, broken_dsl):
        first = auto_layout(broken_dsl, strategy="tree")
        assert auto_layout(broken_dsl, strategy="tree") == first

    def test_creates_and_connects_missing_start_node(self, loop_dsl):
        remove_node(loop_dsl, "loopstart")
        auto_layout(loop_dsl, strategy="tree")

        assert get_node(loop_dsl, "loopstart").type == "custom-loop-start"
        assert [(e.source, e.target) for e in _inner_edges(loop_dsl, "loop")] == [("loopstart", "assign")]
        assert validate_workflow(loop_dsl).valid


class TestHandWrittenYaml:
    """Models may write only the semantic part; layout fills in the canvas details."""

    def test_layout_completes_minimal_yaml(self):
        dsl = load_workflow(HAND_WRITTEN)
        assert not validate_workflow(dsl).valid
        auto_layout(dsl, strategy="tree")

        result = validate_workflow(dsl)
        assert result.valid, [e.message for e in result.errors]
        assert not any("dify-workflow layout" in e.message for e in result.errors)
        assert all(e.data.sourceType and e.data.targetType for e in dsl.workflow.graph.edges)
        assert all(e.zIndex == CHILD_Z_INDEX for e in _inner_edges(dsl, "refine"))


class TestEditing:
    def test_built_loop_is_valid_after_round_trip(self, loop_dsl, tmp_path):
        reloaded = load_workflow(save_workflow(loop_dsl, tmp_path / "loop.yaml"))
        result = validate_workflow(reloaded)
        assert result.valid, [e.message for e in result.errors]
        assert not [e for e in result.errors if "Run 'dify-workflow layout'" in e.message]

        child = get_node(reloaded, "assign")
        assert child.parentId == "loop"
        assert child.zIndex == CHILD_Z_INDEX
        assert child.data.loop_id == "loop"
        assert _inner_edges(reloaded, "loop")[0].zIndex == CHILD_Z_INDEX

    def test_iteration_gets_iteration_metadata(self):
        dsl = DifyDSL()
        iteration = add_node(dsl, NodeType.ITERATION, node_id="it")
        child = add_node(dsl, NodeType.CODE, node_id="step", parent_id="it")
        edge = add_edge(dsl, "itstart", "step")

        assert iteration.data.start_node_id == "itstart"
        assert get_node(dsl, "itstart").data.type == NodeType.ITERATION_START
        assert child.data.iteration_id == edge.data.iteration_id == "it"
        assert edge.data.isInIteration is True

    def test_remove_container_removes_children(self, loop_dsl):
        remove_node(loop_dsl, "loop")
        assert {n.id for n in loop_dsl.workflow.graph.nodes} == {"start", "end"}
        assert loop_dsl.workflow.graph.edges == []

    @pytest.mark.parametrize(("node_type", "parent_id"), [
        ("code", "missing"), ("code", "start"), ("loop", "loop"), ("loop-start", "loop"),
    ])
    def test_rejects_unsupported_placement(self, loop_dsl, node_type, parent_id):
        with pytest.raises(ValueError):
            add_node(loop_dsl, node_type, parent_id=parent_id)


class TestValidation:
    def test_reports_issue_problems(self, broken_dsl):
        messages = [e.message for e in validate_workflow(broken_dsl).errors]
        assert sum("is hidden behind container" in m for m in messages) == 6
        assert sum("outside its container" in m for m in messages) == 1
        # The same 12 problems Dify reported at run time
        assert sum("Variable Assigner items[" in m for m in messages) == 12

    def test_layout_clears_container_warnings(self, broken_dsl):
        auto_layout(broken_dsl, strategy="tree")
        errors = validate_workflow(broken_dsl).errors
        assert all("Variable Assigner" in e.message for e in errors)

    def test_accepts_z_index_of_newer_dify_versions(self, loop_dsl):
        _inner_edges(loop_dsl, "loop")[0].zIndex = 1001  # Dify 1.21 uses 1001 instead of 1002
        assert not any("hidden behind" in e.message for e in validate_workflow(loop_dsl).errors)

    def test_edge_crossing_container_boundary(self, loop_dsl):
        add_edge(loop_dsl, "assign", "end")
        result = validate_workflow(loop_dsl)
        assert any("crosses a container boundary" in e.message for e in result.errors)

    def test_child_scope_includes_container_and_its_upstream(self, loop_dsl):
        start = get_node(loop_dsl, "start")
        start.data.variables = [{"variable": "topic"}]
        code = add_node(loop_dsl, NodeType.CODE, node_id="step", parent_id="loop", data_overrides={
            "variables": [
                {"variable": "arg1", "value_selector": ["start", "topic"]},
                {"variable": "arg2", "value_selector": ["loop", "num"]},
            ],
        })
        add_edge(loop_dsl, "assign", code.id)
        assert not [e for e in validate_checklist(loop_dsl) if e.node_id == "step"]

    def test_outer_node_cannot_reference_child(self, loop_dsl):
        get_node(loop_dsl, "end").data.outputs = [{"variable": "x", "value_selector": ["assign", "output"]}]
        assert any("not upstream" in e.message for e in validate_checklist(loop_dsl))


class TestCli:
    def test_build_loop(self, tmp_path):
        path = str(tmp_path / "wf.yaml")
        runner = CliRunner()
        for args in (
            ["create", "-o", path],
            ["edit", "add-node", "-f", path, "--type", "loop", "--id", "lp"],
            ["edit", "add-node", "-f", path, "--type", "code", "--id", "step", "--parent", "lp"],
            ["edit", "add-edge", "-f", path, "-s", "lpstart", "-t", "step"],
            ["layout", "-f", path],
        ):
            result = runner.invoke(cli, args)
            assert result.exit_code == 0, result.output
        dsl = load_workflow(path)
        assert get_node(dsl, "step").parentId == "lp"
        assert _inner_edges(dsl, "lp")[0].zIndex == CHILD_Z_INDEX

    def test_unknown_parent_is_a_clean_error(self, tmp_path):
        path = str(tmp_path / "wf.yaml")
        runner = CliRunner()
        runner.invoke(cli, ["create", "-o", path])
        result = runner.invoke(cli, ["edit", "add-node", "-f", path, "--type", "code", "--parent", "nope"])
        assert result.exit_code == 1
        assert "not an existing loop or iteration" in result.output
