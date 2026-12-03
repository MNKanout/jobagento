#!/usr/bin/env python3
"""PreToolUse hook for starting a JobAgento subagent.

Each JobAgento agent's model lives in the database, not in its file:
get_settings returns agent_models, the defaults with the user's own choices
on a paid plan, and the main session passes the agent's model when invoking it.
A hook cannot read the database itself, so it checks that the model was passed:

- Claude Code (Agent|Task): requires subagent_type starting with jobagento:
  to pass model in {"haiku", "sonnet", "opus"}.
- Antigravity (invoke_subagent): requires any JobAgento TypeName to pass
  Model in {"flash_lite", "flash", "pro"}, failing closed on malformed input.
"""
from __future__ import annotations

import json
import sys

PREFIX = "jobagento:"
MODELS = frozenset({"haiku", "sonnet", "opus"})

AGY_AGENTS = {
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
AGY_MODELS = frozenset({"flash_lite", "flash", "pro"})


def decide(event: dict) -> str | None:
    """Claude Code: return the reason to deny this call, or None to let it pass."""
    tool_input = event.get("tool_input") or {}
    agent = tool_input.get("subagent_type")
    if not isinstance(agent, str) or not agent.startswith(PREFIX):
        return None
    model = tool_input.get("model")
    if isinstance(model, str) and model in MODELS:
        return None
    name = agent[len(PREFIX):]
    return (f"Start {agent} with its model from the database: call get_settings (once per command) and pass "
            f"model: agent_models['{name}']. Use that value, not a model you choose, then start the agent again.")


def _is_jobagento_type(type_name: object) -> bool:
    return isinstance(type_name, str) and (type_name in AGY_AGENTS or type_name.startswith("jobagento-"))


def _check_agy_entry(type_name: object, model: object) -> str | None:
    """Validate one Antigravity (TypeName, Model) pair; return deny reason or None."""
    if not isinstance(type_name, str):
        return "Invalid TypeName in invoke_subagent: expected a string."
    if type_name not in AGY_AGENTS:
        if type_name.startswith("jobagento-"):
            return f"Unknown JobAgento subagent TypeName {type_name!r}."
        return None
    if isinstance(model, str) and model in AGY_MODELS:
        return None
    mapped = AGY_AGENTS[type_name]
    return (f"Start {type_name} with its model from the database: call get_settings (once per command) and pass "
            f"Model: agent_models_antigravity['{mapped}'] (one of flash_lite, flash, pro). Use that value, not a model you choose, "
            f"then invoke the subagent again.")


def decide_antigravity(event: dict) -> dict:
    """Antigravity decision helper for invoke_subagent PreToolUse events."""
    tool_call = event.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "deny", "reason": "Missing or invalid toolCall in PreToolUse payload."}
    if tool_call.get("name") != "invoke_subagent":
        return {"decision": "allow"}
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return {"decision": "deny", "reason": "Invalid invoke_subagent args: expected a JSON object."}

    has_top_type = "TypeName" in args and args.get("TypeName") is not None
    subagents = args.get("Subagents")

    if has_top_type:
        reason = _check_agy_entry(args.get("TypeName"), args.get("Model"))
        if reason:
            return {"decision": "deny", "reason": reason}

    if subagents is not None:
        if not isinstance(subagents, list):
            return {"decision": "deny", "reason": "Invalid Subagents field: expected a list."}
        for entry in subagents:
            if not isinstance(entry, dict):
                return {"decision": "deny", "reason": "Invalid entry in Subagents: expected a JSON object."}
        if len(subagents) > 1 and any(_is_jobagento_type(e.get("TypeName")) for e in subagents):
            return {
                "decision": "deny",
                "reason": "Spawn JobAgento agents one per invoke_subagent call (they still run in parallel when called separately).",
            }
        for entry in subagents:
            reason = _check_agy_entry(entry.get("TypeName"), entry.get("Model"))
            if reason:
                return {"decision": "deny", "reason": reason}

    if not has_top_type and subagents is None:
        return {"decision": "deny", "reason": "Missing TypeName in invoke_subagent."}

    return {"decision": "allow"}


def main() -> None:
    raw = sys.stdin.read()
    try:
        event = json.loads(raw)
    except Exception as e:
        print(json.dumps({"decision": "deny", "reason": f"require_model hook failed closed on invalid JSON: {e}"}))
        return

    if not isinstance(event, dict):
        print(json.dumps({"decision": "deny", "reason": "Malformed hook input: expected JSON object."}))
        return

    if "toolCall" in event or "hookEventName" in event:
        try:
            print(json.dumps(decide_antigravity(event)))
        except Exception as e:
            print(json.dumps({"decision": "deny", "reason": f"require_model hook failed closed: {e}"}))
        return

    reason = decide(event)
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
