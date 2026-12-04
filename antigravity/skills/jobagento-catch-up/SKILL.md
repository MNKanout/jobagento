---
name: jobagento-catch-up
description: Detailed report on your newest run, including what was done, what failed, and what waits on you.
---

Report on a run: use the `run-id` the user provided if given, else your newest. Do not spawn any agent.

1. `get_run(run_id)` (leave `run_id` out for the newest). If `run` is null, say `No runs yet. Use /jobagento-find-and-apply to start one.` and stop.
2. Output:

```
Last run: <run-id> — <status>

Jobs found: N | Qualified: M | Drafts ready: K | Built: J | Applied: A | Failed: F

WAITING ON YOU:
  • <job_id> — <title> at <company> — <ready to send / apply manually: the note, verbatim, with the link>

NEEDS REWRITE (QA failed):
  • <job_id> — <title> — <one-line summary of the issue>

IN PROGRESS / INCOMPLETE:
  • <job_id> — at <step>

MOVED TO A LATER RUN (from `moved_out`; leave out when empty):
  • <job_id> — <title> → <to_run>

ERRORS:
  • <step>:<job> — <reason from the events>

NEXT ACTIONS:
  - <suggested /jobagento- commands>
```

Qualified comes from each job's `qualified` (the server applies the threshold). A blocker note is copied word for word.
