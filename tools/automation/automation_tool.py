"""LLM tool for timers, watches, and persistent jobs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from agent.runtime.registry import ToolContext, ToolError
from tools.automation import jobs as jobstore


class AutomationError(ToolError):
    """Raised when an automation action fails."""


def run_automation(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action") or "list").strip().lower()
    if action == "list":
        items = [j for j in jobstore.load_jobs() if j.get("enabled", True)]
        all_jobs = jobstore.load_jobs()
        if not all_jobs:
            return "No jobs."
        lines = []
        for job in all_jobs:
            flag = "on" if job.get("enabled", True) else "off"
            lines.append(
                f"{job.get('id')}  {job.get('kind')}  {flag}  {job.get('prompt')}"
            )
        return "\n".join(lines)

    if action == "cancel":
        jid = str(args.get("id") or args.get("job_id") or "").strip()
        if not jid:
            raise AutomationError("cancel requires id")
        if not jobstore.remove_job(jid):
            raise AutomationError(f"no job {jid}")
        if ctx.journal:
            ctx.journal.record(
                tool="automation",
                summary=f"cancel {jid}",
                reversible=False,
            )
        return f"cancelled job {jid}"

    prompt = str(args.get("prompt") or args.get("text") or "").strip()
    if action == "timer":
        seconds = args.get("seconds")
        minutes = args.get("minutes")
        if seconds in (None, ""):
            seconds = float(minutes or 0) * 60
        seconds = float(seconds)
        if seconds <= 0:
            raise AutomationError("timer needs seconds or minutes")
        if not prompt:
            prompt = f"Timer of {int(seconds)}s elapsed."
        job = jobstore.add_job("timer", prompt, seconds=seconds)
        _journal_create(ctx, job)
        return f"timer {job['id']} in {int(seconds)}s"

    if action == "at":
        when = str(args.get("when") or args.get("at") or "").strip()
        if not when:
            raise AutomationError("at requires when (ISO datetime)")
        try:
            datetime.fromisoformat(when)
        except ValueError as exc:
            raise AutomationError("when must be ISO-8601, e.g. 2026-08-21T09:00:00") from exc
        if not prompt:
            prompt = f"Scheduled time {when} reached."
        job = jobstore.add_job("at", prompt, when=when)
        _journal_create(ctx, job)
        return f"job {job['id']} at {when}"

    if action == "watch_file":
        path = str(args.get("path") or "").strip()
        if not path:
            raise AutomationError("watch_file requires path")
        Path(path).expanduser()
        if not prompt:
            prompt = f"File changed: {path}"
        job = jobstore.add_job(
            "watch_file",
            prompt,
            path=str(Path(path).expanduser()),
            cooldown=float(args.get("cooldown") or 5),
        )
        _journal_create(ctx, job)
        return f"watching {path} ({job['id']})"

    if action == "watch_window":
        match = str(args.get("match") or args.get("title") or "").strip()
        if not match:
            raise AutomationError("watch_window requires match")
        if not prompt:
            prompt = f"Window matched {match!r}."
        job = jobstore.add_job(
            "watch_window",
            prompt,
            match=match,
            cooldown=float(args.get("cooldown") or 30),
        )
        _journal_create(ctx, job)
        return f"watching windows for {match!r} ({job['id']})"

    raise AutomationError(
        "unknown action. Use list, timer, at, watch_file, watch_window, cancel."
    )


def _journal_create(ctx: ToolContext, job: dict) -> None:
    if ctx.journal is None:
        return
    jid = job["id"]
    ctx.journal.record(
        tool="automation",
        summary=f"create {job['kind']} {jid}",
        reversible=True,
        inverse=(lambda i=jid: ("cancelled " + i) if jobstore.remove_job(i) else f"job {i} already gone"),
    )


def display_automation(args: dict) -> str:
    action = str(args.get("action") or "list").strip()
    if action == "timer":
        return "set timer"
    if action == "at":
        return f"schedule {args.get('when') or ''}".strip()
    if action == "watch_file":
        return f"watch {args.get('path') or 'file'}"
    if action == "watch_window":
        return f"watch window {args.get('match') or ''}".strip()
    if action == "cancel":
        return f"cancel job {args.get('id') or ''}".strip()
    return "list jobs"
