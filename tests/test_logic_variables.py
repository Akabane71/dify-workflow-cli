"""Static logic checks for data flow: tool parameters, types and unused variables."""

from __future__ import annotations

from typing import Any

import pytest

from dify_workflow.logic_checks.tool_references import check_tool_references
from dify_workflow.logic_checks.unused_variables import check_unused_variables
from dify_workflow.logic_checks.variable_usage import check_variable_usage
from dify_workflow.models import NodeData

from .logic_helpers import assigner, build_graph, condition, end, if_else, loop, node, start, template

ENV = [{"name": "API_URL", "value": "x", "value_type": "string"}]
CONVERSATION = [
    {"name": "history", "value_type": "array[string]", "value": []},
    {"name": "count", "value_type": "number", "value": 0},
]


def code(**outputs: str) -> dict[str, Any]:
    return node("code", "code", outputs={name: {"type": t, "children": None} for name, t in outputs.items()})


class TestToolReferences:
    def _check(self, group: str = "tool_parameters", **tool_input: Any):
        merge = node("merge", "variable-aggregator", variables=[["a", "output"]], advanced_settings={
            "group_enabled": True, "groups": [{"group_name": "Group1", "output_type": "string"}],
        })
        return check_tool_references(build_graph(
            [start(), template("a"), merge, node("other", "tool"),
             node("tool", "tool", **{group: {"text": tool_input}}), template("later")],
            ["start > a", "a > merge", "merge > other", "other > tool", "tool > later"],
            environment_variables=ENV, conversation_variables=CONVERSATION,
        ))

    @pytest.mark.parametrize("tool_input", [
        {"type": "mixed", "value": "Hi {{#start.query#}} {{#a.output#}}"},
        {"type": "variable", "value": ["a", "output"]},
        {"type": "variable", "value": ["merge", "Group1", "output"]},
        {"type": "mixed", "value": "{{#sys.query#}} {{#env.API_URL#}} {{#conversation.count#}}"},
        {"type": "constant", "value": 5},
        {"type": "mixed", "value": "no variables"},
    ])
    def test_valid(self, tool_input):
        assert self._check(**tool_input) == []

    @pytest.mark.parametrize("tool_input, reason", [
        ({"type": "mixed", "value": "{{#missing.text#}}"}, "node 'missing' does not exist"),
        ({"type": "variable", "value": ["missing", "text"]}, "node 'missing' does not exist"),
        ({"type": "constant", "value": "{{#missing.text#}}"}, "node 'missing' does not exist"),
        ({"type": "variable", "value": ["a", "text"]}, "no output 'text'. Available: output"),
        ({"type": "mixed", "value": "{{#start.topic#}}"}, "no output 'topic'. Available: query, amount"),
        ({"type": "mixed", "value": "{{#later.output#}}"}, "does not run before 'tool'"),
        ({"type": "mixed", "value": "{{#env.URL#}}"}, "no env variable named 'URL'"),
        ({"type": "variable", "value": ["a"]}, "expected [<node id>, <output name>]"),
    ])
    def test_invalid(self, tool_input, reason):
        [issue] = self._check(**tool_input)
        assert (issue.level, issue.node_id, issue.field) == ("error", "tool", "tool_parameters.text.value")
        assert reason in issue.message

    def test_plugin_defined_output_is_only_a_warning(self):
        assert [i.level for i in self._check(type="variable", value=["other", "price"])] == ["warning"]

    def test_tool_configurations(self):
        [issue] = self._check("tool_configurations", type="mixed", value="{{#missing.text#}}")
        assert issue.field == "tool_configurations.text.value"
        # Dify passes constant settings on unchanged
        assert self._check("tool_configurations", type="constant", value="{{#missing.text#}}") == []

    def test_tool_inside_a_loop_reads_loop_and_outer_variables(self):
        tool = node("tool", "tool", "loop", tool_parameters={
            "text": {"type": "mixed", "value": "{{#loop.state#}} {{#start.query#}}"},
        })
        graph = build_graph([start(), *loop(), tool], ["start > loop", "loopstart > tool"])
        assert check_tool_references(graph) == []


class TestVariableUsage:
    def _check_condition(self, operator: str, value: str = "x", **outputs: str):
        [name] = outputs
        return check_variable_usage(build_graph(
            [start(), code(**outputs), if_else("check", condition(["code", name], operator, value))],
            ["start > code", "code > check"],
        ))

    @pytest.mark.parametrize("variable_type, operator, value", [
        ("string", "start with", "x"),
        ("number", "≥", "1.5"),
        ("number", "=", "{{#start.amount#}}"),
        ("number", "not empty", ""),
        ("boolean", "is", "true"),
        ("array[string]", "contains", "x"),
        ("object", "empty", ""),
    ])
    def test_valid_conditions(self, variable_type, operator, value):
        assert self._check_condition(operator, value, result=variable_type) == []

    @pytest.mark.parametrize("variable_type, operator", [
        ("array[string]", "is"),
        ("array[string]", "start with"),
        ("string", ">"),
        ("number", "is"),
        ("number", "contains"),
        ("object", "contains"),
    ])
    def test_operator_does_not_fit_the_type(self, variable_type, operator):
        [issue] = self._check_condition(operator, "1", result=variable_type)
        assert (issue.level, issue.node_id) == ("error", "check")
        assert issue.field == "cases[0].conditions[0].comparison_operator"
        assert variable_type in issue.message

    def test_ascii_operator_gets_a_suggestion(self):
        [issue] = self._check_condition(">=", "1", result="number")
        assert "Use '≥'" in issue.message

    def test_number_compared_with_text(self):
        [issue] = self._check_condition(">", "many", result="number")
        assert issue.field == "cases[0].conditions[0].value"

    def test_unenforced_type_is_only_a_warning(self):
        graph = build_graph(
            [start(), node("merge", "variable-aggregator", output_type="number", variables=[["start", "amount"]]),
             if_else("check", condition(["merge", "output"], "is"))],
            ["start > merge", "merge > check"],
        )
        assert [i.level for i in check_variable_usage(graph)] == ["warning"]

    def test_loop_break_condition(self):
        loop_nodes = loop()
        loop_nodes[0]["data"]["break_conditions"] = [condition(["loop", "state"], ">", "1")]
        [issue] = check_variable_usage(build_graph([start(), *loop_nodes], ["start > loop"]))
        assert issue.field == "break_conditions[0].comparison_operator"

    @pytest.mark.parametrize("node_type, field, good, bad", [
        ("iteration", "iterator_selector", "array[object]", "string"),
        ("list-operator", "variable", "array[number]", "array[object]"),
        ("document-extractor", "variable_selector", None, "string"),
    ])
    def test_node_input_types(self, node_type, field, good, bad):
        def check(variable_type: str):
            consumer = node("use", node_type, **{field: ["code", "result"]})
            return check_variable_usage(build_graph([start(), code(result=variable_type), consumer],
                                                    ["start > code", "code > use"]))

        assert good is None or check(good) == []
        [issue] = check(bad)
        assert (issue.level, issue.node_id, issue.field) == ("error", "use", field)

    def test_document_extractor_accepts_files(self):
        graph = build_graph(
            [start(variables=[{"variable": "doc", "type": "file"}]),
             node("use", "document-extractor", variable_selector=["start", "doc"])],
            ["start > use"],
        )
        assert check_variable_usage(graph) == []

    @pytest.mark.parametrize("name, operation, is_valid", [
        ("history", "append", True), ("count", "append", False),
        ("count", "+=", True), ("history", "+=", False), ("history", "over-write", True),
    ])
    def test_assigner_operations(self, name, operation, is_valid):
        graph = build_graph(
            [start(), assigner("save", ["conversation", name], operation=operation)], ["start > save"],
            conversation_variables=CONVERSATION,
        )
        assert (check_variable_usage(graph) == []) is is_valid


class TestUnusedVariables:
    def test_everything_used(self):
        graph = build_graph(
            [start(), template("a", ["start", "query"], ["start", "amount"]), end(["a", "output"])],
            ["start > a", "a > end"],
        )
        assert check_unused_variables(graph) == []

    def test_unused_input_and_output(self):
        graph = build_graph(
            [start(), template("a", ["start", "query"]), end(["start", "query"])], ["start > a", "a > end"])
        issues = check_unused_variables(graph)
        assert [(i.level, i.node_id, i.field) for i in issues] == [
            ("warning", "start", "variables[1]"), ("warning", "a", "outputs"),
        ]
        assert "'amount'" in issues[0].message

    def test_nodes_with_side_effects_are_ignored(self):
        variables = [{"variable": "query"}]
        http = node("call", "http-request", url="https://example.com?q={{#start.query#}}")
        graph = build_graph([start(variables=variables), http, node("tool", "tool")],
                            ["start > call", "call > tool"])
        assert check_unused_variables(graph) == []

    @pytest.mark.parametrize("reader", [
        node("llm", "llm", prompt_config={"jinja2_variables": [
            {"variable": "q", "value_selector": ["start", "query"]}]}),
        node("llm", "llm", memory={"query_prompt_template": "{{#start.query#}}"}),
        node("agent", "agent", agent_parameters={"query": {"type": "mixed", "value": "{{#start.query#}}"}}),
    ])
    def test_references_in_rarely_used_fields_count(self, reader):
        nodes = [start(variables=[{"variable": "query"}]), reader, end([reader["id"], "text"])]
        assert check_unused_variables(build_graph(nodes, [f"start > {reader['id']}"])) == []

    def test_input_used_in_the_opening_statement(self):
        graph = build_graph([start(variables=[{"variable": "name"}])], [],
                            features={"opening_statement": "你好 {{name}}"})
        assert check_unused_variables(graph) == []


def test_memory_query_prompt_survives_a_round_trip():
    node_data = NodeData.model_validate({"type": "llm", "memory": {"query_prompt_template": "{{#sys.query#}}"}})
    assert node_data.model_dump()["memory"]["query_prompt_template"] == "{{#sys.query#}}"
