"""Output variables of each node type."""

from __future__ import annotations

from dify_workflow.editor import add_node
from dify_workflow.models import DifyDSL, DifyWorkflowDSL, NodeType
from dify_workflow.node_outputs import node_outputs


def _output_names(dsl: DifyDSL) -> dict[str, set[str]]:
    return {node.id: set(node_outputs(node).types) for node in dsl.workflow.graph.nodes}


class TestNodeOutputs:
    def test_start_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.START, node_id="s1", data_overrides={
            "variables": [{"variable": "q", "type": "text-input"}]
        })
        outputs = _output_names(dsl)
        assert "q" in outputs["s1"]

    def test_llm_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.LLM, node_id="llm1")
        outputs = _output_names(dsl)
        assert outputs["llm1"] == {"text", "reasoning_content", "usage"}

    def test_tool_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.TOOL, node_id="t1")
        outputs = _output_names(dsl)
        assert outputs["t1"] == {"text", "files", "json"}

    def test_template_transform_output(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.TEMPLATE_TRANSFORM, node_id="tt1")
        outputs = _output_names(dsl)
        assert "output" in outputs["tt1"]

    def test_http_request_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.HTTP_REQUEST, node_id="http1")
        outputs = _output_names(dsl)
        assert outputs["http1"] == {"body", "status_code", "headers", "files"}

    def test_question_classifier_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.QUESTION_CLASSIFIER, node_id="qc1")
        outputs = _output_names(dsl)
        assert outputs["qc1"] == {"class_name", "usage"}

    def test_agent_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.AGENT, node_id="ag1")
        outputs = _output_names(dsl)
        assert outputs["ag1"] == {"text", "files", "json", "usage"}

    def test_parameter_extractor_outputs(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.PARAMETER_EXTRACTOR, node_id="pe1", data_overrides={
            "parameters": [{"name": "city"}, {"name": "date"}]
        })
        outputs = _output_names(dsl)
        assert outputs["pe1"] == {"city", "date", "__is_success", "__reason", "__usage"}

    def test_loop_outputs_use_label(self):
        dsl = DifyWorkflowDSL()
        add_node(dsl, NodeType.LOOP, node_id="lp1", data_overrides={
            "loop_variables": [{"label": "counter"}, {"label": "total"}]
        })
        outputs = _output_names(dsl)
        assert outputs["lp1"] == {"counter", "total"}
