"""Run a selected Workflow draft using difyctl's existing session."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .draft_events import DraftEventError, DraftRun, summarize_draft


def run_draft(
    app_id: str, inputs: dict[str, Any], *, executable: str, timeout: float
) -> DraftRun:
    with TemporaryDirectory(prefix="dify-draft-") as directory:
        inputs_file = Path(directory) / "inputs.json"
        inputs_file.write_text(json.dumps(inputs, ensure_ascii=False), encoding="utf-8")
        command = [
            executable, "test", "console_app", "workflow",
            "--app-id", app_id, "--inputs", f"@{inputs_file}", "--stream",
        ]
        with (Path(directory) / "events.ndjson").open("w+b") as events_file:
            try:
                process = subprocess.run(
                    command, stdin=subprocess.DEVNULL, stdout=events_file,
                    stderr=subprocess.DEVNULL, timeout=timeout, check=False,
                )
            except FileNotFoundError as exc:
                raise DraftEventError("difyctl not found; install it or set --difyctl") from exc
            except subprocess.TimeoutExpired as exc:
                raise DraftEventError(
                    "difyctl timed out; the remote workflow may still be running"
                ) from exc
            events_file.seek(0)
            try:
                run = summarize_draft(line.decode("utf-8") for line in events_file)
            except DraftEventError as exc:
                if process.returncode:
                    raise DraftEventError(
                        f"difyctl exited {process.returncode} without a usable run summary; "
                        "check difyctl help test.console_app.workflow and the active workspace"
                    ) from exc
                raise
    run.client_exit_code = process.returncode
    if process.returncode and run.status == "succeeded":
        run.errors.append({
            "event": "difyctl", "message": f"Client exited {process.returncode}",
        })
    return run
