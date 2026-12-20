"""Dify 1.21.0 event contract and draft CLI regression tests."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from click.testing import CliRunner

from dify_workflow.cli import cli
from dify_workflow.draft_events import DraftEventError, summarize_draft
from tests.fixtures.draft_loop.smoke import EXPECTED_TEXT, prepare, regression_errors


def event(name: str, **payload: Any) -> dict[str, Any]:
    return {"event": name, "task_id": "task", "workflow_run_id": "run", "data": payload}


def loop_events(count: int) -> Iterator[dict[str, Any]]:
    yield event("workflow_started", id="run")
    yield event("loop_started", id="refine", node_id="refine")
    for index in range(count):
        if index > 0:
            yield event("loop_next", id="refine", node_id="refine", index=index)
        yield event("node_started", node_id="judge", id=f"judge-{index}", loop_id="refine")
        yield event(
            "node_finished", node_id="judge", id=f"judge-{index}",
            loop_id="refine", status="succeeded",
        )
    yield event(
        "loop_completed", id="refine", node_id="refine", steps=5 if count else 0,
        status="succeeded",
        execution_metadata={"loop_duration_map": {str(i): 0.1 for i in range(count)}},
    )
    yield event("workflow_finished", id="run", status="succeeded",
                outputs={"result": EXPECTED_TEXT} if count else {"result": ""})


def ndjson(events: list[dict[str, Any]]) -> str:
    return "\n".join(map(json.dumps, events))


@pytest.mark.parametrize("count", [0, 1, 5])
def test_loop_duration_map_not_steps_or_next(count: int) -> None:
    result = CliRunner().invoke(cli, ["draft", "summarize", "-"],
                                input=ndjson(list(loop_events(count))))
    assert result.exit_code == 0, result.output
    summary = json.loads(result.output)
    assert summary["visited"] == ["refine"] + ["judge"] * count
    assert summary["loop_count"] == {"refine": count}
    assert bool(regression_errors(summary)) is (count != 1)


def test_failed_workflow_keeps_node_and_terminal_errors() -> None:
    events = [
        event("node_finished", node_id="judge", id="exec", status="failed", error="bad input"),
        event("workflow_finished", status="failed", error="judge failed"),
    ]
    result = CliRunner().invoke(cli, ["draft", "summarize", "-"], input=ndjson(events))
    assert result.exit_code == 1
    summary = json.loads(result.output)
    assert not summary["ok"]
    assert summary["errors"] == [
        {"event": "node_finished", "message": "bad input", "node_id": "judge"},
        {"event": "workflow_finished", "message": "judge failed"},
    ]


def test_paused_loop_count_is_unknown() -> None:
    events = [event("loop_started", node_id="refine"), event("workflow_paused")]
    run = summarize_draft(ndjson(events).splitlines())
    assert run.status == "paused"
    assert run.loop_count == {"refine": None}


def test_missing_duration_metadata_is_not_zero() -> None:
    events = list(loop_events(1))
    events[-2]["data"].pop("execution_metadata")
    assert summarize_draft(ndjson(events).splitlines()).loop_count == {"refine": None}


@pytest.mark.parametrize("problem", ["no-terminal", "mixed-runs", "duplicate-finish", "bad-json"])
def test_broken_stream_fails_closed(problem: str) -> None:
    events = list(loop_events(1))
    if problem == "no-terminal":
        events.pop()
    elif problem == "mixed-runs":
        events[-1]["workflow_run_id"] = "other"
    elif problem == "duplicate-finish":
        events.append(events[-1])
    lines = ndjson(events).splitlines() + (["{bad"] if problem == "bad-json" else [])
    with pytest.raises(DraftEventError):
        summarize_draft(lines)


def test_draft_run_invokes_native_cli_without_a_shell(tmp_path: Path) -> None:
    import os

    if os.name == "nt":
        pytest.skip("POSIX executable fixture")
    inputs = tmp_path / "inputs.json"
    inputs.write_text('{"topic":"主题"}', encoding="utf-8")
    fake = tmp_path / "fake difyctl"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\nfrom pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "assert args[:5] == ['test', 'console_app', 'workflow', '--app-id', 'scratch']\n"
        "assert args[5] == '--inputs' and args[6].startswith('@') and args[7:] == ['--stream']\n"
        "assert json.loads(Path(args[6][1:]).read_text(encoding='utf-8')) == {'topic': '主题'}\n"
        f"print({ndjson(list(loop_events(1)))!r})\n",
        encoding="utf-8",
    )
    fake.chmod(0o700)
    result = CliRunner().invoke(
        cli, ["draft", "run", "--app-id", "scratch", "--inputs", str(inputs),
              "--difyctl", str(fake)],
    )
    assert result.exit_code == 0, result.output
    assert regression_errors(json.loads(result.output)) == []


def test_prepare_is_model_free_and_mutates_only_stop_target(tmp_path: Path) -> None:
    prepare(tmp_path)
    early = yaml.safe_load((tmp_path / "early.yml").read_text(encoding="utf-8"))
    wrong = yaml.safe_load((tmp_path / "wrong-stop.yml").read_text(encoding="utf-8"))
    normal = {node["id"]: node["data"] for node in early["workflow"]["graph"]["nodes"]}
    mutant = {node["id"]: node["data"] for node in wrong["workflow"]["graph"]["nodes"]}
    assert normal["write"]["type"] == "code"
    assert all(node["type"] not in {"llm", "tool", "http-request"} for node in normal.values())
    assert normal["refine"]["loop_count"] == mutant["refine"]["loop_count"] == 5
    assert normal["refine"]["loop_variables"][1]["value"] == "continue"
    assert mutant["refine"]["break_conditions"][0]["value"] == "never-stop"
    mutant["refine"]["break_conditions"][0]["value"] = "stop"
    assert mutant == normal


@pytest.mark.parametrize("count", [1, 5])
def test_live_accepts_only_expected_pair_member(count: int) -> None:
    from tests.fixtures.draft_loop.live_check import verify

    result = CliRunner().invoke(cli, ["draft", "summarize", "-"], input=ndjson(list(loop_events(count))))
    summary = json.loads(result.output)
    verify(summary, count)
    with pytest.raises(ValueError):
        verify(summary, 6 - count)


@pytest.mark.parametrize(("key", "bad"), [
    ("status", "paused"), ("errors", [{"message": "node failed"}]), ("ok", False),
    ("client_exit_code", 1), ("outputs", {"result": "x"}), ("loop_count", {"refine": None}),
])
def test_live_never_counts_transport_or_wrong_output_as_mutant_detection(key: str, bad: object) -> None:
    from tests.fixtures.draft_loop.live_check import verify

    result = CliRunner().invoke(cli, ["draft", "summarize", "-"], input=ndjson(list(loop_events(5))))
    summary = json.loads(result.output)
    summary[key] = bad
    with pytest.raises(ValueError):
        verify(summary, 5)


@pytest.mark.parametrize(("server", "second"), [
    ("https://existing.example", "b"), ("http://127.0.0.1", "a"), ("", "b"),
    ("https://127.0.0.1@other.example", "b"),
])
def test_live_refuses_nonlocal_or_duplicate_app(server: str, second: str) -> None:
    from tests.fixtures.draft_loop.live_check import scratch_target

    with pytest.raises(ValueError):
        scratch_target(server, "a", second)
