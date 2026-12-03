#!/usr/bin/env python3
"""Antigravity PreToolUse guard for JobAgento subagents and print scripts.

Enforces per-agent tool allowlists, anti-nesting, pinned script and Python
execution, strict flag allowlists, write_file confinement, MCP server
isolation, and atomic print script auto-approval. Always fails closed with
decision="deny" on missing/unreadable transcripts or malformed inputs.
"""
from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

_HOOKS_DIR = Path(__file__).resolve().parent
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))
import allow_print  # noqa: E402

KNOWN_SERVERS = (
    "jobagento_jobagento",
    "jobagento_playwright",
    "jobagento_finder1",
    "jobagento_finder2",
    "jobagento_finder3",
    "jobagento_print",
)

FINDER_BROWSER_TOOLS = frozenset({
    "browser_navigate",
    "browser_navigate_back",
    "browser_snapshot",
    "browser_click",
    "browser_type",
    "browser_press_key",
    "browser_select_option",
    "browser_hover",
    "browser_wait_for",
    "browser_tabs",
    "browser_handle_dialog",
    "browser_evaluate",
    "browser_close",
})

# Exact per-agent MCP allowlists matching plugin/agents/*.md.
# None as the value for a server means any tool on that server is allowed.
AGENT_MCP_ALLOWLIST: dict[str, dict[str, frozenset[str] | None]] = {
    "jobagento-job-finder": {
        "jobagento_jobagento": frozenset({"log_event", "get_rules", "seen_urls", "script_token"}),
        "jobagento_finder1": FINDER_BROWSER_TOOLS,
        "jobagento_finder2": FINDER_BROWSER_TOOLS,
        "jobagento_finder3": FINDER_BROWSER_TOOLS,
    },
    "jobagento-job-verifier": {
        "jobagento_jobagento": frozenset({"log_event", "get_rules", "get_source_cv", "get_job", "save_scores"}),
    },
    "jobagento-cv-writer": {
        "jobagento_jobagento": frozenset({
            "log_event", "get_rules", "get_source_cv", "get_job",
            "get_cv_template", "stage_cv_template", "get_cv_base", "get_drafts", "save_cv",
        }),
    },
    "jobagento-app-writer": {
        "jobagento_jobagento": frozenset({
            "log_event", "get_rules", "get_source_cv", "get_job",
            "get_drafts", "get_example_letters", "save_letter",
        }),
    },
    "jobagento-builder": {
        "jobagento_jobagento": frozenset({"get_rules", "script_token"}),
        "jobagento_print": frozenset({"browser_run_code_unsafe"}),
    },
    "jobagento-qa": {
        "jobagento_jobagento": frozenset({
            "log_event", "get_rules", "get_source_cv", "get_job",
            "get_drafts", "get_build_evidence", "save_qa_result",
        }),
    },
    "jobagento-submitter": {
        "jobagento_jobagento": frozenset({
            "log_event", "get_rules", "get_source_cv", "get_job", "get_drafts",
            "get_settings", "get_attempt", "save_attempt", "script_token",
        }),
        "jobagento_playwright": None,
    },
    "jobagento-submit-verifier": {
        "jobagento_jobagento": frozenset({
            "log_event", "get_rules", "get_source_cv", "get_job", "get_drafts",
            "get_settings", "get_attempt", "save_attempt",
        }),
    },
    "jobagento-sum-writer": {
        "jobagento_jobagento": frozenset({"log_event", "get_rules", "get_run", "end_run"}),
    },
    "jobagento-source-updater": {
        "jobagento_jobagento": frozenset({"get_rules", "get_source_cv", "save_source_section", "save_example_letter"}),
    },
}

READ_FILE_AGENTS = frozenset({
    "jobagento-job-finder",
    "jobagento-submitter",
    "jobagento-submit-verifier",
    "jobagento-source-updater",
})
WRITE_FILE_AGENTS = frozenset({"jobagento-job-finder"})
RUN_COMMAND_AGENTS = frozenset({
    "jobagento-job-finder",
    "jobagento-builder",
    "jobagento-submitter",
    "jobagento-source-updater",
})
ANTI_NESTING_TOOLS = frozenset({
    "invoke_subagent",
    "define_subagent",
    "manage_subagents",
    "swarm",
    "run_workflow",
})
HARMLESS_AGENT_TOOLS = frozenset({"send_message", "update_focus", "update_steps"})
ALLOWED_WRITE_SUFFIXES = frozenset({".json", ".yml"})


def _deny(reason: str) -> dict:
    return {"decision": "deny", "reason": reason}


def _resolve_plugin_scripts_dir() -> Path:
    plugin_root = os.environ.get("PLUGIN_ROOT")
    if plugin_root:
        return (Path(plugin_root).expanduser().resolve() / "scripts")
    here = Path(__file__).resolve()
    if here.parent.name == "hooks" and (here.parent.parent / "scripts").is_dir():
        return (here.parent.parent / "scripts").resolve()
    if here.parent.parent.name == "scripts":
        return here.parent.parent.resolve()
    return (here.parent.parent / "scripts").resolve()


def _resolve_plugin_data_dir() -> Path:
    raw = os.environ.get("PLUGIN_DATA") or str(Path.home() / ".local" / "share" / "jobagento")
    return Path(raw).expanduser().resolve()


def _is_jobagento_name(val: object) -> bool:
    return isinstance(val, str) and (val in AGENT_MCP_ALLOWLIST or val.startswith("jobagento-"))


def _classify_type_name(type_name: str) -> tuple[str, str | None]:
    if type_name in AGENT_MCP_ALLOWLIST:
        return "subagent", type_name
    if type_name.startswith("jobagento-"):
        return "unknown_jobagento", None
    return "non_jobagento", type_name


def _classify_invoke_args(args_obj: object, raw_args: object, msg: dict) -> tuple[str, str | None]:
    """Classify an invoke_subagent call from its args and message envelope.

    Supports both the direct single-agent shape (top-level TypeName) and the
    Subagents list shape used by Antigravity CLI (length 1 for single spawns,
    length > 1 for batches). Never fails closed on unrelated conversations.
    """
    if not isinstance(args_obj, dict):
        if "jobagento-" in str(raw_args):
            return "unknown_jobagento", None
        return "non_jobagento", None

    top_type = args_obj.get("TypeName")
    if isinstance(top_type, str):
        return _classify_type_name(top_type)

    subagents = args_obj.get("Subagents")
    if isinstance(subagents, list):
        has_jobagento = False
        for entry in subagents:
            if isinstance(entry, dict):
                if _is_jobagento_name(entry.get("TypeName")):
                    has_jobagento = True
                    break
            elif "jobagento-" in str(entry):
                has_jobagento = True
                break
        if not has_jobagento:
            return "non_jobagento", None

        # Single-element Subagents wrapper (standard in Antigravity CLI).
        if len(subagents) == 1 and isinstance(subagents[0], dict):
            tn = subagents[0].get("TypeName")
            if isinstance(tn, str):
                return _classify_type_name(tn)
            return "unknown_jobagento", None

        # Multi-element batch containing at least one jobagento-* entry.
        valid_entries = [e for e in subagents if isinstance(e, dict) and isinstance(e.get("TypeName"), str)]
        if len(valid_entries) == len(subagents) and valid_entries:
            unique_types = {e["TypeName"] for e in valid_entries}
            if len(unique_types) == 1:
                return _classify_type_name(next(iter(unique_types)))
            content = msg.get("content")
            if isinstance(content, str) and content:
                matches = [e for e in valid_entries if e.get("Prompt") == content]
                if len(matches) == 1:
                    return _classify_type_name(matches[0]["TypeName"])
        return "unknown_jobagento", None

    if "jobagento-" in str(raw_args):
        return "unknown_jobagento", None
    return "non_jobagento", None


def classify_conversation(transcript_path: object) -> tuple[str, str | None]:
    """Identify whether this conversation is a JobAgento subagent, non-JobAgento, main, or unknown.

    Fails closed ("unknown_jobagento") only when a conversation is or may be a
    JobAgento subagent. Main sessions, unrelated subagents, non-JobAgento
    batches, and corrupt/unreadable message files carrying no JobAgento marker
    are never denied.
    """
    if not isinstance(transcript_path, str) or not transcript_path:
        return "no_transcript", None
    tp = Path(transcript_path)
    messages_dir = tp.parent.parent / "messages"
    if not messages_dir.is_dir():
        return "main", None

    try:
        msg_files = sorted(messages_dir.glob("*.json"))
    except OSError:
        return "main", None

    saw_suspicious_jobagento = False
    for p in msg_files:
        if p.name == "read.json" or not p.is_file():
            continue
        try:
            raw_text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        try:
            msg = json.loads(raw_text)
        except ValueError:
            if "jobagento-" in raw_text:
                saw_suspicious_jobagento = True
            continue
        if not isinstance(msg, dict):
            if "jobagento-" in raw_text:
                saw_suspicious_jobagento = True
            continue
        tc = ((msg.get("sourceMetadata") or {}).get("tool") or {}).get("toolCall")
        if isinstance(tc, dict) and tc.get("name") == "invoke_subagent":
            raw_args = tc.get("argumentsJson")
            try:
                args_obj = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except ValueError:
                if "jobagento-" in str(raw_args):
                    return "unknown_jobagento", None
                return "non_jobagento", None
            return _classify_invoke_args(args_obj, raw_args, msg)

    if saw_suspicious_jobagento:
        return "unknown_jobagento", None
    return "main", None


def _has_shell_injection(cmd: str) -> bool:
    """Detect shell chaining, redirection, backticks, and unescaped $ expansion."""
    in_single = False
    in_double = False
    escaped = False
    for ch in cmd:
        if ch in ("\n", "\r", "\x00"):
            return True
        if escaped:
            escaped = False
            continue
        if ch == "\\" and not in_single:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            continue
        if not in_single and ch in ("`", "$"):
            return True
        if not in_single and not in_double and ch in (";", "&", "|", ">", "<", "(", ")"):
            return True
    return in_single or in_double or escaped


def _is_allowed_python(exe_token: str, cwd: Path) -> bool:
    if exe_token in ("python", "python3"):
        return True
    exe_path = Path(exe_token)
    if exe_path.name not in ("python", "python3"):
        return False
    full = exe_path if exe_path.is_absolute() else (cwd / exe_path)
    venv_bin = (_resolve_plugin_data_dir() / "venv" / "bin").resolve()
    try:
        return full.parent.resolve() == venv_bin
    except OSError:
        return False


def _validate_build_html_args(rest: list[str], allowed_modes: frozenset[str], agent: str) -> dict | None:
    positionals: list[str] = []
    modes: list[str] = []
    tokens_seen = 0
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok in allowed_modes:
            modes.append(tok)
            i += 1
        elif tok == "--token":
            if i + 1 >= len(rest) or not rest[i + 1] or rest[i + 1].startswith("-"):
                return _deny(f"{agent}: --token requires a non-empty token value.")
            tokens_seen += 1
            i += 2
        elif tok.startswith("-"):
            return _deny(f"{agent}: disallowed or ambiguous flag {tok!r} for build_html.py.")
        else:
            positionals.append(tok)
            i += 1
    if len(positionals) != 2 or len(modes) != 1 or tokens_seen != 1:
        return _deny(f"{agent}: build_html.py requires <run_id> <job_id>, one mode in {sorted(allowed_modes)}, and --token <token>.")
    return None


def _validate_ingest_args(rest: list[str], agent: str) -> dict | None:
    seen: dict[str, int] = {"--token": 0, "--snapshot": 0, "--meta": 0}
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok in seen:
            if i + 1 >= len(rest) or not rest[i + 1] or rest[i + 1].startswith("-"):
                return _deny(f"{agent}: {tok} requires a value.")
            seen[tok] += 1
            i += 2
        else:
            return _deny(f"{agent}: disallowed argument {tok!r} for ingest_posting.py.")
    if any(count != 1 for count in seen.values()):
        return _deny(f"{agent}: ingest_posting.py requires --token, --snapshot, and --meta once each.")
    return None


def _validate_fetch_url_args(rest: list[str], agent: str) -> dict | None:
    urls: list[str] = []
    max_bytes_seen = 0
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok == "--max-bytes":
            if i + 1 >= len(rest):
                return _deny(f"{agent}: --max-bytes requires an integer value.")
            try:
                val = int(rest[i + 1])
            except ValueError:
                return _deny(f"{agent}: --max-bytes must be a positive integer.")
            if val <= 0:
                return _deny(f"{agent}: --max-bytes must be positive.")
            max_bytes_seen += 1
            i += 2
        elif tok.startswith("-"):
            return _deny(f"{agent}: disallowed flag {tok!r} for fetch_url.py.")
        else:
            urls.append(tok)
            i += 1
    if len(urls) != 1 or max_bytes_seen > 1 or not urls[0].lower().startswith("https://"):
        return _deny(f"{agent}: fetch_url.py requires exactly one https:// URL and optional --max-bytes <int>.")
    return None


def _check_run_command(agent: str, args: dict, cwd: Path) -> dict:
    cmd = args.get("CommandLine")
    if not isinstance(cmd, str) or not cmd.strip():
        return _deny("run_command requires a non-empty CommandLine.")
    if _has_shell_injection(cmd):
        return _deny(f"{agent}: shell chaining, redirection, backticks, or $ expansion is not allowed.")
    try:
        tokens = shlex.split(cmd)
    except ValueError as e:
        return _deny(f"{agent}: invalid shell quoting: {e}")
    if len(tokens) < 2:
        return _deny(f"{agent}: command must run python3 on an allowed script.")
    if not _is_allowed_python(tokens[0], cwd):
        return _deny(f"{agent}: Python executable must be python, python3, or the plugin venv python, not {tokens[0]!r}.")

    raw_script = Path(tokens[1])
    if ".." in raw_script.parts:
        return _deny(f"{agent}: script path traversal is not allowed: {tokens[1]!r}.")
    scripts_dir = _resolve_plugin_scripts_dir()
    resolved_script = (cwd / raw_script).resolve()
    if resolved_script.parent != scripts_dir:
        return _deny(f"{agent}: script must reside directly in {scripts_dir}, got {resolved_script}.")

    script_name = resolved_script.name
    rest = tokens[2:]

    if agent == "jobagento-job-finder":
        if script_name == "ingest_posting.py":
            err = _validate_ingest_args(rest, agent)
            return err if err else {"decision": "allow"}
        if script_name == "fetch_url.py":
            err = _validate_fetch_url_args(rest, agent)
            return err if err else {"decision": "allow"}
        return _deny(f"{agent} may only run ingest_posting.py or fetch_url.py, not {script_name!r}.")

    if agent == "jobagento-source-updater":
        if script_name != "fetch_url.py":
            return _deny(f"{agent} may only run fetch_url.py, not {script_name!r}.")
        err = _validate_fetch_url_args(rest, agent)
        return err if err else {"decision": "allow"}

    if agent == "jobagento-builder":
        if script_name != "build_html.py":
            return _deny(f"{agent} may only run build_html.py, not {script_name!r}.")
        err = _validate_build_html_args(rest, frozenset({"--candidate", "--publish"}), agent)
        return err if err else {"decision": "allow"}

    if agent == "jobagento-submitter":
        if script_name != "build_html.py":
            return _deny(f"{agent} may only run build_html.py, not {script_name!r}.")
        err = _validate_build_html_args(rest, frozenset({"--pdf", "--discard-pdfs"}), agent)
        return err if err else {"decision": "allow"}

    return _deny(f"{agent} is not permitted to run_command.")


def _check_write_file(agent: str, args: dict) -> dict:
    if agent not in WRITE_FILE_AGENTS:
        return _deny(f"{agent} is not permitted to write files.")
    target = args.get("Path") if "Path" in args else args.get("TargetFile")
    if not isinstance(target, str) or not target:
        return _deny("write_file requires a Path string.")
    p = Path(target)
    if not p.is_absolute():
        return _deny(f"{agent} may only write under /tmp/playwright-mcp/, got relative path {target!r}.")
    if p.suffix.lower() not in ALLOWED_WRITE_SUFFIXES:
        return _deny(f"{agent} may only write .json or .yml files under /tmp/playwright-mcp/, not {p.suffix!r}.")
    if p.is_symlink():
        return _deny(f"{agent} may not write through symlink {target!r}.")
    tmp_root = Path("/tmp/playwright-mcp").resolve()
    resolved = p.resolve()
    if tmp_root not in resolved.parents:
        return _deny(f"{agent} may only write files inside /tmp/playwright-mcp/, not {target!r}.")
    if resolved.suffix.lower() not in ALLOWED_WRITE_SUFFIXES:
        return _deny(f"{agent} may only write .json or .yml files under /tmp/playwright-mcp/, not {resolved.suffix!r}.")
    return {"decision": "allow"}


def _resolve_mcp_call(tool_name: str, args: dict) -> tuple[bool, str | None, str | None, object, bool]:
    """Return (is_mcp, server, mcp_tool, raw_args, needs_json_parse)."""
    if tool_name == "call_mcp_tool":
        server = args.get("ServerName")
        mcp_tool = args.get("ToolName")
        return (
            True,
            server if isinstance(server, str) else None,
            mcp_tool if isinstance(mcp_tool, str) else None,
            args.get("Arguments"),
            True,
        )
    if tool_name.startswith("mcp_"):
        for srv in KNOWN_SERVERS:
            prefix = f"mcp_{srv}_"
            if tool_name.startswith(prefix):
                return True, srv, tool_name[len(prefix):], args, False
        return True, None, tool_name, args, False
    return False, None, None, args, False


def _gate_print_call(server: str | None, raw_args: object, needs_parse: bool, cwd: Path) -> dict:
    if server not in allow_print.ALLOWED_PRINT_SERVERS:
        return _deny(f"browser_run_code_unsafe is only permitted on jobagento_print or jobagento_playwright, not {server!r}.")
    if needs_parse:
        tool_input, err = allow_print.parse_call_arguments(raw_args)
        if err is not None:
            return _deny(err)
    else:
        tool_input = raw_args
    ok, reason = allow_print.validate_print_script(tool_input, cwd)
    return {"decision": "auto_approve" if ok else "deny", "reason": reason}


def decide(event: dict) -> dict:
    """Evaluate PreToolUse event and return Antigravity decision object."""
    tool_call = event.get("toolCall")
    if not isinstance(tool_call, dict):
        return _deny("Missing or invalid toolCall in PreToolUse payload.")
    tool_name = tool_call.get("name")
    args = tool_call.get("args")
    if not isinstance(tool_name, str) or not isinstance(args, dict):
        return _deny("Invalid toolCall name or args.")

    is_mcp, server, mcp_tool, raw_args, needs_parse = _resolve_mcp_call(tool_name, args)
    cwd = allow_print.resolve_cwd(event)

    kind, agent = classify_conversation(event.get("transcriptPath"))
    if kind == "unknown_jobagento":
        return _deny("Cannot verify JobAgento subagent identity (corrupt or ambiguous JobAgento spawn record).")
    if kind == "no_transcript":
        is_jobagento_mcp = is_mcp and (
            (isinstance(server, str) and server.startswith("jobagento_"))
            or (isinstance(mcp_tool, str) and mcp_tool.startswith("mcp_jobagento_"))
        )
        if is_jobagento_mcp:
            return _deny("Cannot verify conversation identity for jobagento MCP tool (missing transcriptPath).")
        return {"decision": "allow"}

    # Outside JobAgento subagents (main session or unrelated subagents):
    # only guard browser_run_code_unsafe on jobagento_* servers.
    if kind != "subagent" or agent not in AGENT_MCP_ALLOWLIST:
        if is_mcp and mcp_tool == "browser_run_code_unsafe" and isinstance(server, str) and server.startswith("jobagento_"):
            return _gate_print_call(server, raw_args, needs_parse, cwd)
        if is_mcp and isinstance(mcp_tool, str) and mcp_tool.startswith("mcp_jobagento_") and mcp_tool.endswith("_browser_run_code_unsafe"):
            return _deny(f"Unexpected browser_run_code_unsafe call {mcp_tool!r}.")
        return {"decision": "allow"}

    # Inside one of the 10 JobAgento subagents: strict isolation.
    if tool_name in ANTI_NESTING_TOOLS:
        return _deny(f"{agent} cannot spawn or manage nested subagents ({tool_name}).")

    if is_mcp:
        if server is None or mcp_tool is None:
            return _deny(f"{agent} cannot call non-JobAgento or malformed MCP tool {tool_name!r}.")
        agent_servers = AGENT_MCP_ALLOWLIST[agent]
        if server not in agent_servers:
            return _deny(f"{agent} is not permitted to use MCP server {server!r}.")
        allowed_tools = agent_servers[server]
        if allowed_tools is not None and mcp_tool not in allowed_tools:
            return _deny(f"{agent} is not permitted to call {server}.{mcp_tool}.")
        if mcp_tool == "browser_run_code_unsafe":
            return _gate_print_call(server, raw_args, needs_parse, cwd)
        return {"decision": "allow"}

    if tool_name in HARMLESS_AGENT_TOOLS:
        return {"decision": "allow"}
    if tool_name == "read_file":
        if agent in READ_FILE_AGENTS:
            return {"decision": "allow"}
        return _deny(f"{agent} is not permitted to read local files.")
    if tool_name == "write_file":
        return _check_write_file(agent, args)
    if tool_name == "run_command":
        if agent in RUN_COMMAND_AGENTS:
            return _check_run_command(agent, args, cwd)
        return _deny(f"{agent} is not permitted to run shell commands.")

    return _deny(f"{agent} is not permitted to call tool {tool_name!r}.")


def main() -> None:
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            print(json.dumps(_deny("Malformed hook input: expected JSON object.")))
            return
        print(json.dumps(decide(event)))
    except Exception as e:
        print(json.dumps(_deny(f"guard_mcp hook failed closed: {e}")))


if __name__ == "__main__":
    main()
