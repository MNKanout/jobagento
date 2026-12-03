---
name: jobagento-write-cover-letter
description: Run appWriter for a job (or all that need a letter). Optional feedback is staged as a rule.
disable-model-invocation: true
---

First read `<plugin_root>/ORCHESTRATOR.md` (where `<plugin_root>` is `JOBAGENTO_PLUGIN_ROOT` from `SessionStart`, or `../../ORCHESTRATOR.md` relative to this skill directory). Use the optional job label and optional feedback text the user provided.

Call `get_settings` once first for `agent_models_antigravity`.

1. **Feedback given:** stage it with `stage_rule(agent: appWriter, title, why, how_to_apply, origin: user_correction)`, general and concise, and tell the user it is staged until `/jobagento-review-feedback`. Also pass it to the writer below.
2. **A `jobagento-app-writer` for that job is still waiting in this session:** send it a follow-up via `send_message`. Otherwise:
3. With a label: `find_job(job: <label>)` and spawn `jobagento-app-writer` (`Model: agent_models_antigravity["appWriter"]`) with `run_id`, `job_id` and `feedback`.
   Without one: `list_jobs(filter: needs_letter)` for the newest run, ask which, then spawn for each.
   - **The job already has a letter** (`get_drafts(run_id, job_id, which: letter)` returns one): spawn it in correction mode: "correction mode: your previous draft is the latest version from `get_drafts`; fix only what the feedback asks". Never start the letter over.
4. Report the version saved and any warnings. The letter needs a fresh build and QA: `/jobagento-build-cv-coverletter <job-id>`.
