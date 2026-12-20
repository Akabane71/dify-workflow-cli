"""CLI entry points for live and recorded Dify Workflow draft runs."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import NoReturn, TextIO

import click

from .cli_shared import output_json
from .draft_events import DraftEventError, DraftRun, summarize_draft
from .draft_runner import run_draft


@click.group()
def draft() -> None:
    """Run a Workflow draft or summarize a recorded difyctl stream as JSON."""


def _emit(run: DraftRun) -> None:
    output_json({**asdict(run), "ok": run.succeeded})
    if not run.succeeded:
        raise click.exceptions.Exit(1)


def _fail(exc: Exception) -> NoReturn:
    output_json({"ok": False, "status": "error", "error": str(exc)})
    raise click.exceptions.Exit(1)


@draft.command("summarize")
@click.argument("events", type=click.File("r", encoding="utf-8-sig"))
def summarize_cmd(events: TextIO) -> None:
    """Read unfiltered difyctl --stream NDJSON. Use '-' for stdin."""
    try:
        run = summarize_draft(events)
    except (DraftEventError, UnicodeError, OSError) as exc:
        _fail(exc)
    _emit(run)


@draft.command("run")
@click.option("--app-id", required=True, help="Workflow draft app ID in difyctl's workspace.")
@click.option("--inputs", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--difyctl", default="difyctl", show_default=True, help="Trusted executable path.")
@click.option("--timeout", type=click.FloatRange(min=0, min_open=True, max=3600),
              default=120.0, show_default=True, help="Local client timeout in seconds.")
def run_cmd(app_id: str, inputs: Path | None, difyctl: str, timeout: float) -> None:
    """Execute an explicitly selected draft (may invoke its configured tools)."""
    try:
        values = json.loads(inputs.read_text(encoding="utf-8-sig")) if inputs else {}
        if not isinstance(values, dict):
            raise DraftEventError("--inputs must contain a JSON object")
        run = run_draft(app_id, values, executable=difyctl, timeout=timeout)
    except (ValueError, OSError) as exc:
        _fail(exc)
    _emit(run)
