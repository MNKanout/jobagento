---
name: jobagento-mark-applied
description: Record that you applied for a job yourself (after pressing send, or applying by hand).
disable-model-invocation: true
---

Use the job label (`dataviter-forskningsradet-211026`) or posting URL the user provided. If none was provided, ask which job.

1. `mark_applied(job: <argument>)`. On `job_not_found`, tell the user and stop; never guess a URL.
2. If it was a job label, tidy up its PDFs: `find_job(job: <label>)` (it returns the job's `run_id` and its permanent `id`), call `script_token`, then run via `run_command` (with `<plugin_root>` and `<plugin_data>` from `JOBAGENTO_PLUGIN_ROOT` and `JOBAGENTO_PLUGIN_DATA` from `SessionStart`):
   ```bash
   "<plugin_data>/venv/bin/python" "<plugin_root>/scripts/build_html.py" <run_id> <id> --discard-pdfs --token <token>
   ```
   (the HTML stays).
3. Answer: `Marked <title> at <company> as applied. It will not be offered again.`
