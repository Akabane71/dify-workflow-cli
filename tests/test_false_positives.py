"""Valid Dify content must not be reported, and the mistakes next to it still must be.

The cases come from Dify's own example workflows and from the frontend ``checkValid`` functions.
"""

from __future__ import annotations

from typing import Any

import pytest

from dify_workflow.models import DifyDSL
from dify_workflow.validator import ValidationError, validate_workflow

from .logic_helpers import build_dsl, condition, end, if_else, node, start, template

CHAT_MODEL = {"provider": "openai", "name": "gpt-4o", "mode": "chat", "completion_params": {}}
NO_CONTEXT = {"enabled": False, "variable_selector": []}
EMPTY_PROMPT = [{"role": "system", "text": ""}]


def _findings(dsl: DifyDSL, node_id: str, level: str = "error") -> list[ValidationError]:
    return [e for e in validate_workflow(dsl).errors if e.node_id == node_id and e.level == level]


def _messages(dsl: DifyDSL, node_id: str, level: str = "error") -> list[str]:
    return [e.message for e in _findings(dsl, node_id, level)]


def _read_output(source: dict[str, Any], output_name: str) -> DifyDSL:
    """start > source > end, where the end node reads one output of the source."""
    source_id = source["id"]
    return build_dsl([start(), source, end([source_id, output_name])], [f"start > {source_id}", f"{source_id} > end"])


def _llm(**node_fields: Any) -> dict[str, Any]:
    return node("llm", "llm", **{
        "model": CHAT_MODEL, "context": NO_CONTEXT, "prompt_template": [{"role": "user", "text": "hi"}], **node_fields,
    })


def _tool(**node_fields: Any) -> dict[str, Any]:
    return node("tool", "tool", provider_id="time", provider_type="builtin", tool_name="now", **node_fields)


# ── Tool settings ───────────────────────────────────────────────────────

@pytest.mark.parametrize("setting", [
    {"type": "constant", "value": "UTC"}, {"type": "mixed", "value": "%Y {{#start.query#}}"},
    {"type": "variable", "value": ["start", "query"]}, {"type": "constant", "value": None},
    {"type": "constant", "value": ["a"]}, "UTC", 5, True, None,
])
def test_tool_setting_accepts_scalars_and_typed_values(setting):
    dsl = _read_output(_tool(tool_parameters={}, tool_configurations={"timezone": setting}), "text")
    assert not _messages(dsl, "tool")


@pytest.mark.parametrize(("setting", "field"), [
    (["UTC"], "tool_configurations.timezone"),
    ({"provider": "openai"}, "tool_configurations.timezone"),
    ({"type": "constant"}, "tool_configurations.timezone"),
    ({"type": "text", "value": "UTC"}, "tool_configurations.timezone.type"),
    ({"type": "mixed", "value": 5}, "tool_configurations.timezone.value"),
    ({"type": "variable", "value": "start.query"}, "tool_configurations.timezone.value"),
])
def test_wrong_tool_setting_is_still_reported(setting, field):
    dsl = _read_output(_tool(tool_configurations={"timezone": setting}), "text")
    assert [e.field for e in _findings(dsl, "tool")] == [field]


# ── Output names ────────────────────────────────────────────────────────

def _grouped_aggregator() -> dict[str, Any]:
    return node("merge", "variable-aggregator", output_type="string", variables=[], advanced_settings={
        "group_enabled": True,
        "groups": [{"group_name": "Group1", "output_type": "string", "variables": [["start", "query"]]}],
    })


STRUCTURED_OUTPUT = {"schema": {"type": "object", "properties": {"city": {"type": "string"}}}}


@pytest.mark.parametrize(("source", "output_name"), [
    (_grouped_aggregator(), "Group1"),
    (_llm(structured_output_enabled=True, structured_output=STRUCTURED_OUTPUT), "structured_output"),
    (_llm(error_strategy="default-value"), "error_message"),
    (_llm(error_strategy="fail-branch"), "error_type"),
    (_tool(output_schema={"properties": {"result": {"type": "object"}}}), "result"),
])
def test_configured_outputs_are_known(source, output_name):
    dsl = _read_output(source, output_name)
    assert not [m for m in _messages(dsl, "end") + _messages(dsl, "end", "warning") if "Invalid variable" in m]


@pytest.mark.parametrize(("source", "output_name"), [
    (_grouped_aggregator(), "output"),
    (_llm(structured_output=STRUCTURED_OUTPUT), "structured_output"),
    (_llm(), "error_message"),
    (node("merge", "variable-aggregator", output_type="string", variables=[["start", "query"]]), "Group1"),
])
def test_missing_output_is_still_an_error(source, output_name):
    dsl = _read_output(source, output_name)
    assert any(f"has no output '{output_name}'" in m for m in _messages(dsl, "end"))


def test_custom_tool_output_is_only_a_warning():
    dsl = _read_output(_tool(), "result")
    assert not _messages(dsl, "end")
    assert any("no standard output 'result'" in m for m in _messages(dsl, "end", "warning"))


# ── Variable assigner v1 ────────────────────────────────────────────────

def _v1_assigner(**node_fields: Any) -> DifyDSL:
    fields = {
        "assigned_variable_selector": ["conversation", "topic"],
        "input_variable_selector": ["start", "query"], "write_mode": "over-write", **node_fields,
    }
    return build_dsl(
        [start(), node("assign", "assigner", **fields), template("after", ["start", "query"])],
        ["start > assign", "assign > after"], conversation_variables=[{"name": "topic", "value_type": "string"}],
    )


@pytest.mark.parametrize("node_fields", [
    {}, {"version": "1"}, {"write_mode": "clear", "input_variable_selector": None},
])
def test_v1_assigner_needs_no_items(node_fields):
    assert not _messages(_v1_assigner(**node_fields), "assign")


@pytest.mark.parametrize(("node_fields", "message"), [
    ({"assigned_variable_selector": []}, "assigned_variable_selector required"),
    ({"input_variable_selector": None}, "input_variable_selector required"),
    ({"input_variable_selector": ["ghost", "text"]}, "non-existent node 'ghost'"),
    ({"version": "2"}, "items required"),
    ({"version": "2", "items": []}, "items required"),
])
def test_incomplete_assigner_is_still_reported(node_fields, message):
    assert any(message in m for m in _messages(_v1_assigner(**node_fields), "assign"))


# ── LLM prompt and memory ───────────────────────────────────────────────

MEMORY = {"window": {"enabled": False, "size": 50}, "query_prompt_template": "{{#sys.query#}}"}


@pytest.mark.parametrize("node_fields", [
    {"prompt_template": EMPTY_PROMPT, "memory": MEMORY},
    {"prompt_template": [{"role": "user", "text": "", "edition_type": "jinja2", "jinja2_text": "hi"}]},
    {"prompt_template": {"text": "Say hi"}, "model": {**CHAT_MODEL, "mode": "completion"}},
])
def test_llm_prompt_is_optional_with_memory_and_may_use_any_format(node_fields):
    dsl = _read_output(_llm(**node_fields), "text")
    assert not [m for m in _messages(dsl, "llm") + _messages(dsl, "llm", "warning") if "prompt" in m]


@pytest.mark.parametrize("node_fields", [
    {"prompt_template": EMPTY_PROMPT},
    {"prompt_template": EMPTY_PROMPT, "memory": {"enabled": False}},
    {"prompt_template": {"text": ""}, "model": {**CHAT_MODEL, "mode": "completion"}},
])
def test_empty_llm_prompt_is_still_reported(node_fields):
    assert "LLM node: prompt required" in _messages(_read_output(_llm(**node_fields), "text"), "llm")


@pytest.mark.parametrize(("memory", "is_reported"), [(MEMORY, False), (None, True), ({"enabled": False}, True)])
def test_chatflow_memory_warning_follows_dify(memory, is_reported):
    dsl = build_dsl([start(), _llm(memory=memory), node("answer", "answer", answer="{{#llm.text#}}")],
                    ["start > llm", "llm > answer"])
    dsl.app.mode = "advanced-chat"
    assert any("memory enabled" in m for m in _messages(dsl, "llm", "warning")) == is_reported


# ── Conditions ──────────────────────────────────────────────────────────

def _file_condition(**attribute: Any) -> dict[str, Any]:
    return {**condition(["sys", "files"], "contains", ""), "sub_variable_condition": {
        "logical_operator": "and", "conditions": [{"key": "type", "comparison_operator": "in", **attribute}],
    }}


VALID_CONDITIONS = [
    {**condition(["start", "agree"]), "varType": "boolean", "value": False},
    {**condition(["start", "agree"]), "varType": "boolean", "value": True},
    condition(["sys", "files"], "exists", ""),
    _file_condition(value=["image"]),
]
INCOMPLETE_CONDITIONS = [
    condition(["start", "query"], "is", ""),
    {"variable_selector": ["start", "query"], "comparison_operator": "is", "value": None},
    _file_condition(value=[]),
]
CHECKBOX_INPUT = [{"variable": "agree", "label": "agree", "type": "checkbox"}, {"variable": "query"}]


def _if_else_with(checked: dict[str, Any]) -> DifyDSL:
    return build_dsl([start(variables=CHECKBOX_INPUT), if_else("check", checked), end(["start", "query"])],
                     ["start > check", "check:true > end", "check:false > end"])


def _loop_with(checked: dict[str, Any]) -> DifyDSL:
    nodes = [start(variables=CHECKBOX_INPUT), node("check", "loop", loop_count=3, break_conditions=[checked])]
    return build_dsl(nodes, ["start > check"])


@pytest.mark.parametrize("build", [_if_else_with, _loop_with])
@pytest.mark.parametrize("checked", VALID_CONDITIONS)
def test_condition_with_value_is_accepted(build, checked):
    assert not [m for m in _messages(build(checked), "check") if "required" in m]


@pytest.mark.parametrize("build", [_if_else_with, _loop_with])
@pytest.mark.parametrize("checked", INCOMPLETE_CONDITIONS)
def test_condition_without_value_is_still_reported(build, checked):
    assert any("condition value required" in m for m in _messages(build(checked), "check"))
