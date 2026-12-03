---
name: jobagento-verify
description: Score one or more saved job postings against your CV.
disable-model-invocation: true
---

Call `get_settings` once first, and start `jobagento-job-verifier` via `invoke_subagent` with `Model: agent_models_antigravity["jobVerifier"]`.

1. Newest run: `list_jobs` (no `run_id`).
2. With a job label from the user: check it is in the run, then spawn `jobagento-job-verifier` with `run_id` and that `job_id`.
   With `--all` or no argument: `list_jobs(filter: unscored)` and spawn one `jobagento-job-verifier` with every `job_id` in it. If none, say so.
3. Report each score and whether it qualified, with the threshold jobVerifier returned.
