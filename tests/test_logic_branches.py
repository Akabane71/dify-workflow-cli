"""Static logic checks for control flow: branches, loops and parallel writes."""

from __future__ import annotations

import pytest

from dify_workflow.logic_checks.branch_edges import check_branch_edges
from dify_workflow.logic_checks.branch_variables import check_branch_variables
from dify_workflow.logic_checks.loop_conditions import check_loop_conditions
from dify_workflow.logic_checks.parallel_writes import check_parallel_writes

from .logic_helpers import assigner, build_graph, condition, end, if_else, loop, node, start, template

CLASSES = [{"id": "refund", "name": "退款"}, {"id": "other", "name": "其他"}]
STATE = ["conversation", "state"]


class TestBranchEdges:
    def test_connected_branches_are_valid(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b")],
            ["start > check", "check:true > a", "check:false > b"],
        )
        assert check_branch_edges(graph) == []

    def test_unknown_handle_is_an_error_that_lists_valid_handles(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b")],
            ["start > check", "check:yes > a", "check:true > a", "check:false > b"],
        )
        [issue] = check_branch_edges(graph)
        assert (issue.level, issue.node_id, issue.field) == ("error", "check", "sourceHandle")
        assert "'yes'" in issue.message
        assert "'true' (IF), 'false' (ELSE)" in issue.message

    def test_default_handle_on_branch_node_is_an_error(self):
        graph = build_graph([start(), if_else("check"), template("a")], ["start > check", "check > a"])
        assert [i.level for i in check_branch_edges(graph)] == ["error", "warning"]

    def test_open_branch_is_a_warning(self):
        graph = build_graph([start(), if_else("check"), template("a")], ["start > check", "check:true > a"])
        [issue] = check_branch_edges(graph)
        assert issue.level == "warning"
        assert "'false' (ELSE)" in issue.message

    def test_open_else_inside_a_loop_ends_the_round(self):
        graph = build_graph(
            [start(), *loop(), if_else("check", parent="loop"), node("stop", "loop-end", "loop")],
            ["start > loop", "loopstart > check", "check:true > stop"],
        )
        assert check_branch_edges(graph) == []

    def test_classifier_handles_are_class_ids(self):
        nodes = [start(), node("route", "question-classifier", classes=CLASSES), template("a")]
        valid = build_graph(nodes, ["start > route", "route:refund > a", "route:other > a"])
        assert check_branch_edges(valid) == []

        by_name = build_graph(nodes, ["start > route", "route:退款 > a", "route:other > a"])
        issues = check_branch_edges(by_name)
        assert [i.level for i in issues] == ["error", "warning"]
        assert "'refund' (退款)" in issues[0].message

    def test_human_input_actions_and_timeout(self):
        nodes = [start(), node("ask", "human-input", user_actions=[{"id": "ok", "title": "OK"}]), template("a")]
        valid = build_graph(nodes, ["start > ask", "ask:ok > a", "ask:__timeout > a"])
        assert check_branch_edges(valid) == []
        [issue] = check_branch_edges(build_graph(nodes, ["start > ask", "ask:ok > a"]))
        assert "'__timeout'" in issue.message

    def test_duplicate_branch_id(self):
        classes = [{"id": "1", "name": "a"}, {"id": "1", "name": "b"}]
        graph = build_graph(
            [start(), node("route", "question-classifier", classes=classes), template("a")],
            ["start > route", "route:1 > a"],
        )
        [issue] = check_branch_edges(graph)
        assert issue.level == "error" and "used by 2 branches" in issue.message

    def test_fail_branch_needs_error_strategy(self):
        edges = ["start > call", "call > a", "call:fail-branch > b"]
        rest = [start(), template("a"), template("b")]
        valid = build_graph([*rest, node("call", "http-request", error_strategy="fail-branch")], edges)
        assert check_branch_edges(valid) == []
        [issue] = check_branch_edges(build_graph([*rest, node("call", "http-request")], edges))
        assert issue.level == "error" and "error_strategy" in issue.message

    def test_wrong_handle_on_plain_node_is_a_warning(self):
        graph = build_graph([start(), template("a")], ["start:true > a"])
        assert [i.level for i in check_branch_edges(graph)] == ["warning"]


class TestBranchVariables:
    BRANCHES = ["start > check", "check:true > a", "check:false > b"]

    def test_variable_from_one_branch_used_after_the_merge(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b"), template("merge", ["a", "output"])],
            [*self.BRANCHES, "a > merge", "b > merge"],
        )
        [issue] = check_branch_variables(graph)
        assert (issue.level, issue.node_id) == ("warning", "merge")
        assert issue.field == "variables[0].value_selector"
        assert "'a.output'" in issue.message

    def test_use_on_the_own_branch_is_valid(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b"), template("next", ["a", "output"])],
            [*self.BRANCHES, "a > next"],
        )
        assert check_branch_variables(graph) == []

    def test_aggregator_is_the_recommended_fix(self):
        merge = node("merge", "variable-aggregator", output_type="string",
                     variables=[["a", "output"], ["b", "output"]])
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b"), merge, template("use", ["merge", "output"])],
            [*self.BRANCHES, "a > merge", "b > merge", "merge > use"],
        )
        assert check_branch_variables(graph) == []

    def test_parallel_branches_always_run(self):
        graph = build_graph(
            [start(), template("a"), template("b"), template("merge", ["a", "output"])],
            ["start > a", "start > b", "a > merge", "b > merge"],
        )
        assert check_branch_variables(graph) == []

    def test_node_reached_by_every_branch_is_certain(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b"), template("both"),
             template("use", ["both", "output"])],
            [*self.BRANCHES, "a > both", "b > both", "both > use"],
        )
        assert check_branch_variables(graph) == []

    def test_end_node_may_list_the_result_of_every_branch(self):
        nodes = [start(), if_else("check"), template("a"), template("b")]
        edges = [*self.BRANCHES, "a > end", "b > end"]
        assert check_branch_variables(build_graph([*nodes, end(["a", "output"], ["b", "output"])], edges)) == []
        [issue] = check_branch_variables(build_graph([*nodes, end(["a", "output"])], edges))
        assert issue.node_id == "end"

    def test_normal_output_is_missing_on_the_fail_branch(self):
        nodes = [start(), node("call", "http-request", error_strategy="fail-branch")]
        edges = ["start > call", "call > ok", "call:fail-branch > failed"]
        valid = build_graph(
            [*nodes, template("ok", ["call", "body"]), template("failed", ["call", "error_message"])], edges)
        assert check_branch_variables(valid) == []
        swapped = build_graph(
            [*nodes, template("ok", ["call", "error_message"]), template("failed", ["call", "body"])], edges)
        assert {i.node_id for i in check_branch_variables(swapped)} == {"ok", "failed"}

    def test_reference_from_inside_a_loop(self):
        graph = build_graph(
            [start(), if_else("check"), template("a"), template("b"), *loop(),
             template("inner", ["a", "output"], ["loop", "state"], parent="loop")],
            [*self.BRANCHES, "a > loop", "b > loop", "loopstart > inner"],
        )
        [issue] = check_branch_variables(graph)
        assert issue.node_id == "inner"

    def test_break_condition_on_a_node_that_may_be_skipped(self):
        nodes = [start(), if_else("check", parent="loop"), template("a", parent="loop"),
                 template("b", parent="loop")]
        edges = ["start > loop", "loopstart > check", "check:true > a", "check:false > b"]
        [issue] = check_branch_variables(build_graph([*nodes, *loop(["a", "output"])], edges))
        assert (issue.node_id, issue.field) == ("loop", "break_conditions[0].variable_selector")

    def test_many_sequential_branches_are_fully_explored(self):
        """2^40 different runs: equal states must be merged."""
        nodes, edges, previous = [start(), template("first")], ["start > first"], "first"
        for i in range(40):
            nodes += [if_else(f"if{i}"), template(f"x{i}"), template(f"y{i}"), template(f"join{i}")]
            edges += [f"{previous} > if{i}", f"if{i}:true > x{i}", f"if{i}:false > y{i}",
                      f"x{i} > join{i}", f"y{i} > join{i}"]
            previous = f"join{i}"
        nodes += [template("last", ["first", "output"], ["x0", "output"])]
        graph = build_graph(nodes, [*edges, f"{previous} > last"])
        [issue] = check_branch_variables(graph)
        assert "'x0.output'" in issue.message


class TestLoopConditions:
    EDGES = ["start > loop", "loopstart > work"]

    def test_condition_without_update_is_an_error(self):
        graph = build_graph([start(), *loop(["loop", "state"]), template("work", parent="loop")], self.EDGES)
        [issue] = check_loop_conditions(graph)
        assert (issue.level, issue.field) == ("error", "break_conditions[0].variable_selector")
        assert "writes [loop, state]" in issue.message

    @pytest.mark.parametrize("selector, work", [
        (["loop", "state"], assigner("work", ["loop", "state"], "loop")),
        (STATE, assigner("work", STATE, "loop")),
        (["work", "output"], template("work", parent="loop")),
    ])
    def test_updated_conditions_are_valid(self, selector, work):
        assert check_loop_conditions(build_graph([start(), *loop(selector), work], self.EDGES)) == []

    def test_assigner_outside_the_loop_does_not_count(self):
        graph = build_graph(
            [start(), assigner("before", STATE), *loop(STATE), template("work", parent="loop")],
            ["start > before", "before > loop", "loopstart > work"],
        )
        assert [i.level for i in check_loop_conditions(graph)] == ["error"]

    def test_only_a_warning_if_the_loop_can_still_stop(self):
        one_of_two = build_graph(
            [start(), *loop(["start", "query"], ["work", "output"]), template("work", parent="loop")], self.EDGES)
        loop_end = build_graph(
            [start(), *loop(["start", "query"]), node("work", "loop-end", "loop")], self.EDGES)
        for graph in (one_of_two, loop_end):
            assert [i.level for i in check_loop_conditions(graph)] == ["warning"]

    @pytest.mark.parametrize("value, operator, expected", [
        ("{{#work.output#}}", "is", []),                     # node inside the loop
        ("{{#conversation.state#}}", "is", []),              # written inside the loop
        ("{{#start.amount#}}", "is", ["error"]),             # fixed on both sides
        ("{{#work.output#}}", "not empty", ["error"]),       # the operator ignores the value
    ])
    def test_variables_in_the_comparison_value_count(self, value, operator, expected):
        loop_nodes = loop()
        loop_nodes[0]["data"]["break_conditions"] = [condition(["start", "query"], operator, value)]
        graph = build_graph(
            [start(), *loop_nodes, template("work", parent="loop"), assigner("save", STATE, "loop")],
            [*self.EDGES, "work > save"],
        )
        assert [i.level for i in check_loop_conditions(graph)] == expected


class TestParallelWrites:
    WRITERS = [assigner("w1", STATE), assigner("w2", STATE)]

    def test_parallel_branches_writing_the_same_variable(self):
        graph = build_graph([start(), *self.WRITERS], ["start > w1", "start > w2"])
        [issue] = check_parallel_writes(graph)
        assert issue.level == "warning"
        assert "'conversation.state'" in issue.message

    @pytest.mark.parametrize("edges", [
        ["start > w1", "w1 > w2"],
        ["start > check", "check:true > w1", "check:false > w2"],
    ])
    def test_sequential_or_exclusive_writes_are_valid(self, edges):
        assert check_parallel_writes(build_graph([start(), if_else("check"), *self.WRITERS], edges)) == []

    def test_parallel_writes_to_different_variables_are_valid(self):
        graph = build_graph(
            [start(), assigner("w1", STATE), assigner("w2", ["conversation", "other"])],
            ["start > w1", "start > w2"],
        )
        assert check_parallel_writes(graph) == []

    @pytest.mark.parametrize("is_parallel, expected", [(True, 1), (False, 0)])
    def test_write_inside_iteration(self, is_parallel, expected):
        graph = build_graph(
            [start(), node("each", "iteration", is_parallel=is_parallel),
             node("eachstart", "iteration-start", "each"), assigner("w1", STATE, "each")],
            ["start > each", "eachstart > w1"],
        )
        assert len(check_parallel_writes(graph)) == expected

    def test_version_1_assigner(self):
        writers = [node(i, "assigner", assigned_variable_selector=STATE, write_mode="over-write")
                   for i in ("w1", "w2")]
        assert len(check_parallel_writes(build_graph([start(), *writers], ["start > w1", "start > w2"]))) == 1
