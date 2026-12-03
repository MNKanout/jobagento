---
name: jobagento-build-cv-coverletter
description: Build, check and publish the CV and cover letter for one job. Does not apply.
disable-model-invocation: true
---

First read `<plugin_root>/ORCHESTRATOR.md` (where `<plugin_root>` is `JOBAGENTO_PLUGIN_ROOT` from `SessionStart`, or `../../ORCHESTRATOR.md` relative to this skill directory). Use the job label (`job-id`) the user provided; it is required, never bulk-build. If none was provided, ask which job label to build. The order is always builder `candidate` → print check → qa → (pass, or warn with no fail) → builder `publish`. Nothing publishes without a QA pass on the exact candidate.

1. `find_job(job: <label>)` for its `run_id`, then `get_run(run_id)` for its status and `get_drafts(run_id, job_id)`.
   - It needs a CV and a letter; otherwise say which writer to run and stop.
   - Application `applied`: say so and ask before building again. `expired`: say so and ask before building.
   - Already built: ask "This job was already built. Rebuild?"
2. Show the title, company and latest QA status.
3. Call `get_settings` once for `agent_models_antigravity`, then spawn `jobagento-builder` (`Model: agent_models_antigravity["builder"]`) with `run_id`, `job_id`, `mode: candidate`, `plugin_root`, and `plugin_data`.
4. **Print check, then qa, with the playbook's correction loop** (step 6): a print violation or a QA fail goes back to the writer that owns it, which fixes only what was flagged, then a fresh candidate, a print check and a re-review by the same qa. Send writers and qa that are waiting in this session a follow-up via `send_message`; otherwise spawn them in correction mode on their latest draft. Keep the agent `conversationId` values as the playbook says, and stop at its cap.
   - `pass`, or `warn` with no fail → step 5.
   - Stopped at the cap → show the remaining issues with their `responsible_agent`. Do not publish.
5. Spawn `jobagento-builder` (`Model: agent_models_antigravity["builder"]`) with `run_id`, `job_id`, `mode: publish`, `plugin_root`, and `plugin_data`. Report the local paths, or the refusal verbatim. After a publish, call `promote_cv_template(run_id, job_id)` and report the template update if it returns `promoted: true`.

The pipeline stops here. To apply: `/jobagento-submit <job-id>`, or open `cv.html` and print it, then `/jobagento-mark-applied <job-id>`.
