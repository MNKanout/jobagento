---
description: Set what happened with one or more jobs - open, applied, expired (the ad closed) or apply manually
argument-hint: "<open | applied | expired | apply_manually> <job-id | url> [<job-id | url> ...]"
---

`$ARGUMENTS` is a status followed by one or more job labels (`dataviter-forskningsradet-211026`) or posting URLs. If the status or the jobs
are missing, ask. The statuses:

- `open`: not applied yet. It stays open even if its deadline has passed.
- `applied`: you applied (`/jobagento:mark-applied` does the same for one job).
- `expired`: the ad has closed. It is no longer offered.
- `apply_manually`: the pipeline cannot send it; you apply yourself.

1. **One call for all of them:** `set_application_status(status, jobs: [{job}, ...])`. A label names one
   job: pass it alone (a `run_id` with it is not needed). Pass URLs as they are. On `job_not_found`,
   nothing was changed: name the jobs in `details.unknown` and stop; never guess a URL.
2. **Only for `applied`:** tidy up the PDFs of each returned job that has a `run_id` and an `id` (the job's permanent id): call `script_token` once, then
   for each one run
   ```bash
   "${CLAUDE_PLUGIN_DATA}/venv/bin/python" "${CLAUDE_PLUGIN_ROOT}/scripts/build_html.py" <run_id> <id> --discard-pdfs --token <token>
   ```
   (the HTML stays). If this fails, say so, but the status is already saved.
3. Answer one line per job: `<title> at <company> → <Open | Applied | Expired | Apply manually>`, using the URL when
   there is no title.
