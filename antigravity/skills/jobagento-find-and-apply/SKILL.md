---
name: jobagento-find-and-apply
description: Start a new job-application run, find jobs, tailor a CV and letter for the best match, and fill its application for you to send.
disable-model-invocation: true
---

First read `<plugin_root>/ORCHESTRATOR.md` (where `<plugin_root>` is `JOBAGENTO_PLUGIN_ROOT` from `SessionStart`, or `../../ORCHESTRATOR.md` relative to this skill directory), the playbook for every step below, and follow it exactly.

Run the full pipeline (its section "Pipeline") for one job:

1. `get_settings`. Stop with the `missing` items if `setup_needed`. Use the location the user provided if any, else the first of `countries`.
2. `start_run`, then the queue, then jobFinder and jobVerifier batches until one job qualifies (at most `max_postings_per_run` postings scanned).
3. For that job: the template lookup, cvWriter, appWriter, builder `candidate`, the print check, qa, the correction loop (`discard_cv_template` on the cap), builder `publish`, then `promote_cv_template`.
4. Fill the application with `/jobagento-submit`'s steps 2 onward. The user presses send.
5. Present the outcome: **Ready to send** (where the filled form is open, and to run `/jobagento-mark-applied <job_id>` after sending) or **Apply manually** with the note and link, plus the local HTML paths.
6. Count the tokens (the playbook's step 10), then spawn `jobagento-sum-writer` at the end or on interruption.

Enforce every budget guard. If a job-app tool answers `not_authenticated`, tell the user to open **Customizations > Installed > MCP Servers > jobagento > Authenticate** (or run `/mcp` in the `agy` CLI) and sign in; on `subscription_required`, point them to `/jobagento-setup`; on `run_limit_reached`, say the plan's jobs for today are used up and point them to `/jobagento-status`.
