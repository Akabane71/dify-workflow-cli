"""Summarize one Dify Workflow draft run from difyctl's NDJSON stream."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any


class DraftEventError(ValueError):
    """The stream is incomplete, mixed, or malformed."""


@dataclass
class DraftRun:
    run_id: str | None = None
    status: str = "incomplete"
    visited: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    loop_count: dict[str, int | None] = field(default_factory=dict)
    outputs: dict[str, Any] | None = None
    errors: list[dict[str, str]] = field(default_factory=list)
    client_exit_code: int = 0

    @property
    def succeeded(self) -> bool:
        return self.status == "succeeded" and self.client_exit_code == 0


def _events(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise DraftEventError(f"Invalid JSON on event line {line_number}") from exc
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            raise DraftEventError(f"Expected an event object on line {line_number}")
        yield event


def _require_string(fields: dict[str, Any], key: str, event: str) -> str:
    value = fields.get(key)
    if not isinstance(value, str) or not value:
        raise DraftEventError(f"{event} is missing a valid {key}")
    return value


def _record_error(
    run: DraftRun, event: str, message: object, node_id: str | None = None
) -> None:
    entry = {"event": event, "message": str(message or "No error detail returned")}
    if node_id is not None:
        entry["node_id"] = node_id
    run.errors.append(entry)


def _record_terminal(run: DraftRun, event: str, payload: dict[str, Any]) -> None:
    run.status = (
        "paused" if event == "workflow_paused"
        else _require_string(payload, "status", event)
    )
    outputs = payload.get("outputs")
    if outputs is not None and not isinstance(outputs, dict):
        raise DraftEventError(f"{event} outputs must be an object or null")
    run.outputs = outputs
    if payload.get("error") or run.status in {"failed", "stopped", "partial-succeeded"}:
        _record_error(run, event, payload.get("error"))


_RUN_EVENTS = {
    "workflow_started", "workflow_finished", "workflow_paused",
    "node_started", "node_finished", "loop_started", "loop_completed",
    "iteration_started",
}


def _record_node(
    run: DraftRun, event: str, payload: dict[str, Any], finished_ids: set[str]
) -> None:
    node_id = _require_string(payload, "node_id", event)
    if event == "node_started":
        run.visited.append(node_id)
        return
    execution_id = _require_string(payload, "id", event)
    if execution_id in finished_ids:
        raise DraftEventError("Duplicate node_finished execution ID")
    finished_ids.add(execution_id)
    status = _require_string(payload, "status", event)
    if status == "succeeded":
        run.completed.append(node_id)
    if payload.get("error") or status in {"failed", "exception"}:
        _record_error(run, event, payload.get("error"), node_id)


def _record_loop(
    run: DraftRun, event: str, payload: dict[str, Any], open_loops: Counter[str]
) -> None:
    node_id = _require_string(payload, "node_id", event)
    if event == "loop_started":
        run.visited.append(node_id)
        run.loop_count.setdefault(node_id, 0)
        open_loops[node_id] += 1
        return
    if not open_loops[node_id]:
        raise DraftEventError("loop_completed without a matching loop_started")
    open_loops[node_id] -= 1
    metadata = payload.get("execution_metadata")
    durations = metadata.get("loop_duration_map") if isinstance(metadata, dict) else None
    # Dify 1.21.0 sends one duration entry per finished body execution.
    # 'steps' may be the configured cap, and 'loop_next' omits the first body.
    previous = run.loop_count[node_id]
    run.loop_count[node_id] = (
        previous + len(durations) if previous is not None and isinstance(durations, dict) else None
    )
    if payload.get("status") == "failed" or payload.get("error"):
        _record_error(run, event, payload.get("error"), node_id)


def summarize_draft(lines: Iterable[str]) -> DraftRun:
    """Retain repeat node visits and count completed loop bodies from metadata."""
    run = DraftRun()
    finished_ids: set[str] = set()
    open_loops: Counter[str] = Counter()
    for item in _events(lines):
        event = item["event"]
        if event not in _RUN_EVENTS and event != "error":
            continue
        workflow_run_id = item.get("workflow_run_id")
        if event != "error":
            workflow_run_id = _require_string(item, "workflow_run_id", event)
        if workflow_run_id is not None:
            if run.run_id is not None and run.run_id != workflow_run_id:
                raise DraftEventError("Expected exactly one workflow run")
            run.run_id = workflow_run_id
        if run.status != "incomplete":
            # Dify may emit an outer error after a failed workflow_finished.
            if event != "error":
                raise DraftEventError(f"Unexpected {event} after terminal event")
            if run.status == "succeeded":
                run.status = "failed"
        if event == "error":
            run.status = "failed"
            _record_error(run, event, item.get("message") or item.get("code"))
            continue
        payload = item.get("data")
        if not isinstance(payload, dict):
            raise DraftEventError(f"{event} is missing its data object")
        if event in {"workflow_finished", "workflow_paused"}:
            _record_terminal(run, event, payload)
        elif event in {"node_started", "node_finished"}:
            _record_node(run, event, payload, finished_ids)
        elif event in {"loop_started", "loop_completed"}:
            _record_loop(run, event, payload, open_loops)
        elif event == "iteration_started":
            run.visited.append(_require_string(payload, "node_id", event))
    for node_id, count in open_loops.items():
        if count:
            run.loop_count[node_id] = None
    if run.status == "incomplete":
        raise DraftEventError("Missing terminal event; stream may have been interrupted")
    return run
