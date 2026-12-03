---
name: jobagento-submit
description: Fill the application form for a published job; submitter fills it in a visible browser, submitVerifier checks it, and you press send.
disable-model-invocation: true
---

Auto-submit is off: the agents fill and check the form, and **you** press send.

Use the job label (`job-id`) the user provided. Without one, use the newest built job (`list_jobs(filter: built)`).

Call `get_settings` once first, and start each agent with `invoke_subagent` using its model from `agent_models_antigravity`: `Model: agent_models_antigravity["submitter"]`, `Model: agent_models_antigravity["submitVerifier"]`. Note `plugin_root` and `plugin_data` from `SessionStart`'s `JOBAGENTO_PLUGIN_ROOT` and `JOBAGENTO_PLUGIN_DATA`.

1. **Resolve the job:** `find_job(job: <label>)`. If it is not built, tell the user to run `/jobagento-build-cv-coverletter <job-id>` first and stop. If `get_run(run_id)` shows its application as `applied`, say so and stop.
2. **Fill.** Spawn `jobagento-submitter` with `run_id`, `job_id`, `plugin_root`, and `plugin_data`.
   - `prepared` → step 3.
   - `apply_manually` → step 5.
   - `failed` with `not_built`, or a build error (`qa_evidence_mismatch`, `print_tool_failure`, ...) → the build is no longer what QA approved. Fix it through `/jobagento-build-cv-coverletter`; never retry this directly.
3. **Check.** Spawn `jobagento-submit-verifier` with `run_id`, `job_id` and the `attempt_id` submitter returned.
   - `pass` → step 4.
   - `fail` → `get_attempt(run_id, job_id)` and send its `verifier_issues` back to step 2 as the submitter's `issues`. You do not count rounds: submitVerifier does, and returns `apply_manually` on its third fail.
   - `apply_manually` → step 5.
   - Do not surface verifier fails to the user mid-loop.
4. **Hand over.** Tell the user: the form for `<title>` at `<company>` is filled and checked in the open Chrome window (and the review screenshot is at `<builds_dir>/submission/review.png`). Check it, press send yourself, then run `/jobagento-mark-applied <job-id>`.
5. **Apply manually.** Relay the agent's `note` word for word, with the application link. Once the user has applied by hand, they run `/jobagento-mark-applied <job-id>`.

Rules:
- Never fill a form, answer a form question, or press send yourself.
- Never save an attempt status yourself; the two agents do.
- Do not log the spawns yourself: each agent logs its own start and result.
