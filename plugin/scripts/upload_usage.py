#!/usr/bin/env python3
"""scripts/upload_usage.py: send a run's token use to the job-app server, for
the office's electricity meter.

    python3 scripts/upload_usage.py --run-id <run_id> --token <script token> [--host auto|claude|antigravity]

The orchestrator runs it at the end of a run, before sumWriter. Claude Code
and Antigravity record every model call's token counts in session transcripts
on this computer. This reads the transcripts of the run's sessions and sends
one row of numbers per session through the server's record_usage tool.

Only numbers and ids leave this computer: never a prompt, a reply, a CV or a
file name. A failure here never stops a run.

Always prints exactly one JSON status line as the last line of stdout.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from jobapp_api import Api, ApiError  # beside this file, in scripts/ and plugin/scripts/

# Transcripts older than this cannot hold a run that is ending now.
RECENT_S = 3 * 86400
KINDS = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")
USAGE_KEYS = {"input_tokens": "input_tokens", "cache_read_input_tokens": "cache_read_tokens",
              "cache_creation_input_tokens": "cache_write_tokens", "output_tokens": "output_tokens"}
PLAIN = re.compile(r"^[A-Za-z0-9_-]+$")
MODEL = re.compile(r"^[A-Za-z0-9._-]+$")
AGENT = re.compile(r"^[A-Za-z]+$")
ISO_OFFSET_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")

AGY_AGENT_MAP = {
    "jobagento-job-finder": "jobFinder",
    "jobagento-job-verifier": "jobVerifier",
    "jobagento-cv-writer": "cvWriter",
    "jobagento-app-writer": "appWriter",
    "jobagento-builder": "builder",
    "jobagento-qa": "qa",
    "jobagento-submitter": "submitter",
    "jobagento-submit-verifier": "submitVerifier",
    "jobagento-sum-writer": "sumWriter",
    "jobagento-source-updater": "sourceUpdater",
}


def projects_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser() / "projects"


def antigravity_roots() -> list[Path]:
    return [Path.home() / ".gemini" / name / "brain" for name in ("antigravity", "antigravity-cli", "antigravity-ide")]


def records(path: Path):
    """The transcript's JSON lines; a line that does not parse is skipped."""
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                yield line, json.loads(line)
            except ValueError:
                continue


def _valid_pos_int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _parse_ts(ts: object) -> datetime | None:
    if not isinstance(ts, str) or not ISO_OFFSET_TS.match(ts):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def counts_of(usage: dict) -> dict:
    """One call's tokens. With iterations, their sum: they are the call's rounds."""
    rounds = usage.get("iterations")
    parts = rounds if isinstance(rounds, list) and rounds else [usage]
    total = dict.fromkeys(KINDS, 0)
    for part in parts:
        if not isinstance(part, dict):
            continue
        for key, kind in USAGE_KEYS.items():
            total[kind] += _valid_pos_int(part.get(key))
    return total


def tally(lines, since: str | None = None, until: str | None = None) -> dict | None:
    """The calls in these transcript records (optionally between two
    timestamps), each counted once by its message id. None if there are none."""
    calls: dict[str, tuple[str, str, dict]] = {}
    for _line, rec in lines:
        msg = rec.get("message")
        if rec.get("type") != "assistant" or not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
            continue
        model, ts, mid = msg.get("model"), rec.get("timestamp") or "", msg.get("id")
        # Claude Code's own placeholder replies are not model calls.
        if not isinstance(model, str) or not MODEL.match(model) or not mid:
            continue
        if (since and ts < since) or (until and ts > until):
            continue
        # The last line of a call carries its final counts.
        calls[mid] = (model, ts, counts_of(msg["usage"]))
    if not calls:
        return None
    total = dict.fromkeys(KINDS, 0)
    per_model: dict[str, int] = {}
    for model, _ts, counts in calls.values():
        for kind in KINDS:
            total[kind] += counts[kind]
        per_model[model] = per_model.get(model, 0) + 1
    stamps = sorted(ts for _m, ts, _c in calls.values() if ts)
    return {
        "model": max(per_model, key=lambda m: (per_model[m], m)), "calls": len(calls), **total,
        "first_call_at": stamps[0] if stamps else None, "last_call_at": stamps[-1] if stamps else None,
    }


def first_prompt(lines) -> str:
    for _line, rec in lines:
        msg = rec.get("message")
        if rec.get("type") == "user" and isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def agent_of(transcript: Path) -> str:
    """The agent's name from Claude Code's meta file: jobagento:cvWriter -> cvWriter."""
    try:
        kind = json.loads(transcript.with_suffix(".meta.json").read_text()).get("agentType", "")
    except (OSError, ValueError):
        kind = ""
    name = str(kind).rsplit(":", 1)[-1]
    return name if AGENT.match(name) else "unknown"


def collect(run_id: str, root: Path, now: float | None = None) -> list[dict]:
    """One row per Claude Code session of the run: each agent's, and the
    orchestrator's session that spawned them."""
    now = time.time() if now is None else now
    recent = lambda path: now - path.stat().st_mtime <= RECENT_S  # noqa: E731
    marker = f"run_id: {run_id}"
    rows, sessions = [], set()
    for path in sorted(root.glob("*/*/subagents/agent-*.jsonl")):
        if not recent(path):
            continue
        lines = list(records(path))
        if marker not in [line.strip() for line in first_prompt(lines).splitlines()]:
            continue
        totals = tally(lines)
        session = path.parent.parent
        if totals and PLAIN.match(path.stem):
            rows.append({
                "conversation_id": path.stem,
                "agent": agent_of(path),
                "parent_conversation_id": session.name if PLAIN.match(session.name) else None,
                "provider": "claude-code",
                **totals,
            })
        sessions.add(session.with_suffix(".jsonl"))
    for path in sorted(sessions):
        if not path.is_file() or not PLAIN.match(path.stem):
            continue
        lines = list(records(path))
        mentions = sorted(rec.get("timestamp") for line, rec in lines if run_id in line and rec.get("timestamp"))
        totals = tally(lines, mentions[0], mentions[-1]) if mentions else None
        if totals:
            rows.insert(0, {
                "conversation_id": path.stem,
                "parent_conversation_id": None,
                "agent": "orchestrator",
                "provider": "claude-code",
                **totals,
            })
    return rows


def tally_antigravity(lines, since: datetime | None = None, until: datetime | None = None) -> dict | None:
    """Tally PLANNER_RESPONSE records from an Antigravity transcript.jsonl."""
    calls = 0
    total = dict.fromkeys(KINDS, 0)
    per_model: dict[str, int] = {}
    stamps: list[tuple[datetime, str]] = []

    for _line, rec in lines:
        if not isinstance(rec, dict) or rec.get("type") != "PLANNER_RESPONSE":
            continue
        model = rec.get("model")
        if not isinstance(model, str) or not MODEL.match(model):
            continue
        raw_ts = rec.get("created_at")
        dt = _parse_ts(raw_ts)
        if since is not None or until is not None:
            if dt is None:
                continue
            if since is not None and dt < since:
                continue
            if until is not None and dt > until:
                continue
        calls += 1
        total["input_tokens"] += _valid_pos_int(rec.get("input_tokens"))
        total["cache_read_tokens"] += _valid_pos_int(rec.get("cache_read_tokens"))
        total["output_tokens"] += _valid_pos_int(rec.get("output_tokens"))
        per_model[model] = per_model.get(model, 0) + 1
        if dt is not None and isinstance(raw_ts, str):
            stamps.append((dt, raw_ts))

    if not calls:
        return None
    stamps.sort(key=lambda pair: pair[0])
    return {
        "model": max(per_model, key=lambda m: (per_model[m], m)),
        "calls": calls,
        **total,
        "first_call_at": stamps[0][1] if stamps else None,
        "last_call_at": stamps[-1][1] if stamps else None,
    }


def _match_antigravity_subagent(conv_dir: Path, marker: str) -> tuple[str, str | None] | None:
    """Find the invoke_subagent message matching marker regardless of filename order."""
    messages_dir = conv_dir / ".system_generated" / "messages"
    if not messages_dir.is_dir():
        return None
    for p in sorted(messages_dir.glob("*.json")):
        if p.name == "read.json" or not p.is_file():
            continue
        try:
            msg = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(msg, dict):
            continue
        tool_meta = (msg.get("sourceMetadata") or {}).get("tool")
        if not isinstance(tool_meta, dict):
            continue
        tc = tool_meta.get("toolCall")
        if not isinstance(tc, dict) or tc.get("name") != "invoke_subagent":
            continue
        raw_args = tc.get("argumentsJson")
        try:
            args_obj = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except ValueError:
            continue
        if not isinstance(args_obj, dict):
            continue
        entry = None
        if isinstance(args_obj.get("Prompt"), str):
            entry = args_obj
        elif isinstance(args_obj.get("Subagents"), list):
            subs = [s for s in args_obj["Subagents"] if isinstance(s, dict)]
            if len(subs) == 1:
                entry = subs[0]
            elif len(subs) > 1:
                content = msg.get("content")
                if isinstance(content, str) and content:
                    exact = [s for s in subs if s.get("Prompt") == content]
                    if len(exact) == 1:
                        entry = exact[0]
        if entry is None:
            continue
        prompt = entry.get("Prompt")
        if not isinstance(prompt, str):
            continue
        if marker not in [line.strip() for line in prompt.splitlines()]:
            continue
        type_name = entry.get("TypeName")
        agent = AGY_AGENT_MAP.get(type_name, "unknown") if isinstance(type_name, str) else "unknown"
        parent_id = tool_meta.get("conversationId") or msg.get("sender")
        if not isinstance(parent_id, str) or not PLAIN.match(parent_id):
            parent_id = None
        return agent, parent_id
    return None


def collect_antigravity(
    run_id: str,
    brain_roots: list[Path] | tuple[Path, ...] | None = None,
    now: float | None = None,
) -> list[dict]:
    """Collect Antigravity subagent and orchestrator token usage rows for run_id."""
    now = time.time() if now is None else now
    roots = antigravity_roots() if brain_roots is None else list(brain_roots)
    marker = f"run_id: {run_id}"
    rows: list[dict] = []
    seen_convs: set[str] = set()
    parent_ids: set[str] = set()

    for root in roots:
        if not root.is_dir():
            continue
        for conv_dir in sorted(root.iterdir()):
            if not conv_dir.is_dir() or not PLAIN.match(conv_dir.name) or conv_dir.name in seen_convs:
                continue
            transcript = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            if not transcript.is_file():
                continue
            if now - transcript.stat().st_mtime > RECENT_S:
                continue
            matched = _match_antigravity_subagent(conv_dir, marker)
            if matched is None:
                continue
            agent, parent_id = matched
            lines = list(records(transcript))
            totals = tally_antigravity(lines)
            if totals:
                seen_convs.add(conv_dir.name)
                rows.append({
                    "conversation_id": conv_dir.name,
                    "parent_conversation_id": parent_id,
                    "agent": agent,
                    "provider": "antigravity",
                    **totals,
                })
            if parent_id:
                parent_ids.add(parent_id)

    for parent_id in sorted(parent_ids):
        if parent_id in seen_convs:
            continue
        for root in roots:
            parent_transcript = root / parent_id / ".system_generated" / "logs" / "transcript.jsonl"
            if not parent_transcript.is_file():
                continue
            lines = list(records(parent_transcript))
            mention_dts: list[datetime] = []
            for line, rec in lines:
                if run_id in line and isinstance(rec, dict):
                    dt = _parse_ts(rec.get("created_at"))
                    if dt is not None:
                        mention_dts.append(dt)
            if not mention_dts:
                break
            mention_dts.sort()
            totals = tally_antigravity(lines, mention_dts[0], mention_dts[-1])
            if totals:
                seen_convs.add(parent_id)
                rows.insert(0, {
                    "conversation_id": parent_id,
                    "parent_conversation_id": None,
                    "agent": "orchestrator",
                    "provider": "antigravity",
                    **totals,
                })
            break

    return rows


def collect_for_host(run_id: str, host: str = "auto") -> list[dict]:
    if host == "claude":
        return collect(run_id, projects_dir())
    if host == "antigravity":
        return collect_antigravity(run_id, antigravity_roots())
    claude_rows = collect(run_id, projects_dir())
    agy_rows = collect_antigravity(run_id, antigravity_roots())
    seen: set[str] = set()
    combined: list[dict] = []
    for row in claude_rows + agy_rows:
        cid = row["conversation_id"]
        if cid not in seen:
            seen.add(cid)
            combined.append(row)
    return combined


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--token", required=True, help="a job-app script token, from the script_token tool")
    parser.add_argument("--host", choices=("auto", "claude", "antigravity"), default="auto")
    args = parser.parse_args()
    if not PLAIN.match(args.run_id):
        print(json.dumps({"status": "failed", "error": "invalid_id", "message": "run_id must be a plain id"}))
        sys.exit(1)
    try:
        rows = collect_for_host(args.run_id, host=args.host)
        result = Api(args.token).call("record_usage", {"run_id": args.run_id, "rows": rows})
    except ApiError as e:
        print(json.dumps({"status": "failed", "error": e.error, "message": e.message}))
        sys.exit(1)
    except OSError as e:
        print(json.dumps({"status": "failed", "error": "io_error", "message": str(e)}))
        sys.exit(1)
    print(json.dumps({"status": "ok", "run_id": args.run_id, "sessions": len(rows),
                      "recorded": result.get("recorded", 0),
                      "tokens": sum(r[k] for r in rows for k in KINDS)}))


if __name__ == "__main__":
    main()
