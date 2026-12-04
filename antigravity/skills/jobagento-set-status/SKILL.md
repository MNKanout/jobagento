---
name: jobagento-set-status
description: Set what happened with one or more jobs, including open, applied, expired (the ad closed), or apply manually.
disable-model-invocation: true
---

Use the status and one or more job labels (`dataviter-forskningsradet-211026`) or posting URLs the user provided. If the status or the jobs are missing, ask. The statuses:

- `open`: not applied yet. It stays open even if its deadline has passed.
- `applied`: you applied (`/jobagento-mark-applied` does the same for one job).
- `expired`: the ad has closed. It is no longer offered.
- `apply_manually`: the pipeline cannot send it; you apply yourself.

1. **One call for all of them:** `set_application_status(status, jobs: [{job}, ...])`. A label names one job: pass it alone (a `run_id` with it is not needed). Pass URLs as they are. On `job_not_found`, nothing was changed: name the jobs in `details.unknown` and stop; never guess a URL.
2. **Only for `applied`:** tidy up the PDFs of each returned job that has a `run_id` and an `id` (the job's permanent id): call `script_token` once, then for each one run via `run_command` (with `<plugin_root>` and `<plugin_data>` from `JOBAGENTO_PLUGIN_ROOT` and `JOBAGENTO_PLUGIN_DATA` from `SessionStart`):
   ```bash
   "<plugin_data>/venv/bin/python" "<plugin_root>/scripts/build_html.py" <run_id> <id> --discard-pdfs --token <token>
   ```
   (the HTML stays). If this fails, say so, but the status is already saved.
3. Answer one line per job: `<title> at <company> → <Open | Applied | Expired | Apply manually>`, using the URL when there is no title.
