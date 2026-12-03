#!/usr/bin/env python3
"""PreToolUse hook for the Playwright server's run-code tool.

The build script asks the browser to print the CV and letter (Claude Code's
sandbox can refuse Chrome started from a script), by writing a print script
and having the agent run it with browser_run_code_unsafe. That tool runs any
JavaScript outside the sandbox, so this hook decides every call to it:

- allow, without asking, a print script exactly as build_html.py writes it:
  in jobagento/.print/, named print-<32 hex>.js, read back by print_script.parse
  to the very text render() writes, printing only build pages to .print PDFs;
- deny everything else, so a page the agents read can never get code run.

Supports both Claude Code and Antigravity PreToolUse payloads. On Antigravity
or malformed input, the hook always fails closed with decision="deny".
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

_PARENT = Path(__file__).resolve().parent.parent
for _candidate in (_PARENT / "scripts", _PARENT):
    if (_candidate / "print_script.py").is_file():
        sys.path.insert(0, str(_candidate))
        break
import print_script  # noqa: E402

ALLOWED_PRINT_SERVERS = frozenset({"jobagento_print", "jobagento_playwright"})


def resolve_cwd(event: dict) -> Path:
    """Resolve working directory from event cwd, workspacePaths, or os.getcwd()."""
    cwd_val = event.get("cwd")
    if isinstance(cwd_val, str) and cwd_val:
        return Path(cwd_val)
    ws = event.get("workspacePaths")
    if isinstance(ws, list) and ws and isinstance(ws[0], str) and ws[0]:
        return Path(ws[0])
    return Path(os.getcwd())


def parse_call_arguments(raw_args: object) -> tuple[dict | None, str | None]:
    """Parse call_mcp_tool Arguments from a dict or JSON object string."""
    if isinstance(raw_args, dict):
        return raw_args, None
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
        except ValueError:
            return None, "Invalid JSON in call_mcp_tool Arguments."
        if not isinstance(parsed, dict):
            return None, "call_mcp_tool Arguments must decode to a JSON object."
        return parsed, None
    return None, "call_mcp_tool Arguments must be a JSON object or JSON object string."


def validate_print_script(tool_input: object, cwd: Path) -> tuple[bool, str]:
    """Verify tool_input points only to a valid print script under jobagento/.print/."""
    if not isinstance(tool_input, dict):
        return False, "Only the build script's print files may run here."
    if tool_input.get("code"):
        return False, "Only the build script's print files may run here, never code passed in the call."
    name = tool_input.get("filename")
    if not isinstance(name, str) or not name:
        return False, "Only the build script's print files may run here."
    # As jobapp_home() in build_html.py: jobagento/ in the folder the agent runs in.
    home = Path(os.environ.get("JOBAPP_HOME") or cwd / "jobagento").expanduser().resolve()
    cache, builds = home / ".print", home / "builds"
    path = (cwd / name).resolve()
    if path.parent != cache or not print_script.NAME_RE.fullmatch(path.name):
        return False, f"{name} is not a print file the build script wrote (in {cache})."
    try:
        prints = print_script.parse(path.read_text(encoding="utf-8"))
    except OSError as e:
        return False, f"could not read {path}: {e}"
    if prints is None:
        return False, f"{path} is not exactly a print script the build writes."
    for job in prints:
        url = urlsplit(job["html"])
        page = Path(unquote(url.path)).resolve()
        pdf = Path(job["pdf"]).resolve()
        if url.scheme != "file" or url.netloc or page.suffix != ".html" or builds not in page.parents:
            return False, f"{job['html']} is not a page in {builds}."
        if pdf.parent != cache or pdf.suffix != ".pdf" or str(pdf) != job["pdf"]:
            return False, f"{job['pdf']} is not a PDF in {cache}."
    return True, "A print-check of this job's CV and cover letter, written by the build script."


def decide(event: dict) -> tuple[str, str]:
    """Claude Code decision helper returning ('allow'|'deny', reason)."""
    tool_input = event.get("tool_input") or {}
    ok, reason = validate_print_script(tool_input, resolve_cwd(event))
    return ("allow" if ok else "deny"), reason


def decide_antigravity(event: dict) -> dict:
    """Antigravity decision helper supporting lazy call_mcp_tool and eager mcp_* tools."""
    tool_call = event.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "deny", "reason": "Missing or invalid toolCall in PreToolUse payload."}
    tool_name = tool_call.get("name")
    args = tool_call.get("args")
    if not isinstance(tool_name, str) or not isinstance(args, dict):
        return {"decision": "deny", "reason": "Invalid toolCall name or args."}

    if tool_name == "call_mcp_tool":
        if args.get("ToolName") != "browser_run_code_unsafe":
            return {"decision": "allow"}
        server = args.get("ServerName")
        if not isinstance(server, str) or server not in ALLOWED_PRINT_SERVERS:
            return {
                "decision": "deny",
                "reason": f"browser_run_code_unsafe is only permitted on jobagento_print or jobagento_playwright, not {server!r}.",
            }
        tool_input, err = parse_call_arguments(args.get("Arguments"))
        if err is not None:
            return {"decision": "deny", "reason": err}
    elif tool_name.startswith("mcp_") and tool_name.endswith("_browser_run_code_unsafe"):
        server = tool_name[len("mcp_"):-len("_browser_run_code_unsafe")]
        if server not in ALLOWED_PRINT_SERVERS:
            return {
                "decision": "deny",
                "reason": f"browser_run_code_unsafe is only permitted on jobagento_print or jobagento_playwright, not {server!r}.",
            }
        tool_input = args
    else:
        return {"decision": "deny", "reason": f"Unexpected tool {tool_name!r} passed to allow_print hook."}

    ok, reason = validate_print_script(tool_input, resolve_cwd(event))
    return {"decision": "auto_approve" if ok else "deny", "reason": reason}


def main() -> None:
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            print(json.dumps({"decision": "deny", "reason": "Malformed hook input: expected JSON object."}))
            return
        if "toolCall" in event or "hookEventName" in event:
            print(json.dumps(decide_antigravity(event)))
            return
        decision, reason = decide(event)
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))
    except Exception as e:
        print(json.dumps({"decision": "deny", "reason": f"allow_print hook failed closed: {e}"}))


if __name__ == "__main__":
    main()
