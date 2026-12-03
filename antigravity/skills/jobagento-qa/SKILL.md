---
name: jobagento-qa
description: Run qa for a job (or all that need it) to check the CV and cover letter for accuracy and quality.
disable-model-invocation: true
---

First read `<plugin_root>/ORCHESTRATOR.md` (where `<plugin_root>` is `JOBAGENTO_PLUGIN_ROOT` from `SessionStart`, or `../../ORCHESTRATOR.md` relative to this skill directory). This command never publishes: it makes a fresh candidate when needed and gets a QA verdict. `/jobagento-build-cv-coverletter` publishes.

Call `get_settings` once first for `agent_models_antigravity`.

1. **One job** (when the user provided a job label): `find_job(job: <label>)` for its `run_id`, then `get_drafts(run_id, job_id)` and `get_build_evidence(run_id, job_id)`.
   - No CV or no letter: tell the user which writer to run first and stop.
   - No candidate, or the candidate's `created_at` is older than either draft's: spawn `jobagento-builder` (`Model: agent_models_antigravity["builder"]`) with `run_id`, `job_id`, `mode: candidate`, `plugin_root`, and `plugin_data` first. QA needs fresh print evidence.
   - A `jobagento-qa` for that job is still waiting in this session: send it a re-review follow-up via `send_message` ("re-review: a new candidate is ready"). Otherwise spawn `jobagento-qa` (`Model: agent_models_antigravity["qa"]`) with `run_id` and `job_id`. On `fail`, show the issues grouped by `responsible_agent`, with concrete suggestions.
2. **No job label provided:** `list_jobs(filter: needs_qa)` for the newest run. Show the list and ask which to run (or all). For each: the same candidate-first check, then `jobagento-qa`. Respect `max_agents` (and at most 20 agents at once).
