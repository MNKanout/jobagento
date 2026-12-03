# JobAgento, Google Antigravity plugin

A team of agents that finds jobs, tailors your CV and cover letter for each one, fact-checks them against your real CV, builds print-ready files, and fills the application form for you to send. It runs in Google Antigravity on your own account. Your data (CV, jobs, drafts, learned rules) lives on the hosted JobAgento server, behind your login.

## What you need

- Google Antigravity IDE or `agy` CLI
- Python 3.10+, Google Chrome, Node.js (for the browser tools), and poppler (`brew install poppler` on macOS, `apt install poppler-utils` on Debian/Ubuntu)
- A JobAgento account: you create it the first time you sign in

The plugin checks these when a session starts and tells you what is missing. It keeps its own small Python environment in its data folder; nothing is installed into your system Python.

## Install

```bash
agy plugin install https://github.com/MNKanout/jobagento/tree/main/antigravity
```

Then sign in via OAuth: open **Customizations > Installed > MCP Servers > jobagento > Authenticate** (or run `/mcp` in the `agy` CLI), and follow the browser. You enter your email, receive a code, and enter the code. That creates your account.

**Optional sandbox tip:** In Antigravity's default sandbox, helper scripts (`upload_photo.py`, `ingest_posting.py`, `build_html.py`, `check_postings.py`, `upload_usage.py`) talk to `mcp.jobagento.com`. Allowing `read_url(mcp.jobagento.com)` lets those scripts run smoothly without extra prompts.

Then run `/jobagento-setup`. It asks for your CV (a PDF, Word or text file), your contact details, the job titles and countries to search, and optionally a few of your own cover letters and a photo. Run it again whenever something changes.

## Use

| Command | What it does |
|---|---|
| `/jobagento-setup` | Your CV, contact details, job titles, countries, examples, photo |
| `/jobagento-add-source <url or file>` | Add a project or role to your CV from a repo, website or file |
| `/jobagento-status` | Signed in? Subscription? Setup complete? |
| `/jobagento-find-and-apply [country]` | One full run: find, score, write, check, build, fill the form |
| `/jobagento-apply-url <url>` | The same for one posting you found |
| `/jobagento-pending` | One line: what waits on you |
| `/jobagento-catch-up [run-id]` | The newest run (or named run) in detail |
| `/jobagento-submit [job-id]` | Fill a built job's form for you to send |
| `/jobagento-mark-applied <job-id or url>` | Record that you sent it (or applied by hand) |
| `/jobagento-set-status <status> <job>...` | Mark jobs open, applied, expired (the ad closed) or apply manually |
| `/jobagento-check-expired` | Check whether the ads waiting on you have closed, then mark them expired |
| `/jobagento-mark-template <family> <job> [label]` | Make a job's built CV the starting point for that kind of role |
| `/jobagento-review-feedback [agent]` | Approve or reject the lessons the agents learned |
| `/jobagento-write-cv [job] [feedback]` | Run cvWriter for a job (or all that need a CV) |
| `/jobagento-write-cover-letter [job] [feedback]` | Run appWriter for a job (or all that need a letter) |
| `/jobagento-qa [job]` | Run qa for a job (or all that need it) |
| `/jobagento-verify [job or --all]` | Score saved postings against your CV |
| `/jobagento-build-cv-coverletter <job>` | Build, check and publish the CV and cover letter for one job |
| `/jobagento-browser-login [url]` | Log in to a job platform once in the plugin's Chrome |
| `/jobagento-delete-account` | Delete your account and all its data, for good |

**Your data.** It is stored in the EU (Supabase, Ireland). See the privacy policy and terms at https://mcp.jobagento.com/privacy and https://mcp.jobagento.com/terms. You can also check in on your runs and jobs in the web Office at https://jobagento.com.

**It never sends an application.** The submitter fills the form in a visible Chrome window and stops before the send button. You check it and press send.

Built files go to `jobagento/builds/<role>-<date>/` in the folder you run Antigravity from (set `JOBAPP_HOME` to use another folder). Open `cv.html` in a browser and print it to PDF if you want one.

## How it fits together

- `agents/`, `skills/`, `ORCHESTRATOR.md`: the prompts and slash-command skills. The main session reads `ORCHESTRATOR.md` and delegates each step to a subagent via `invoke_subagent`.
- `mcp_config.json`: the hosted **jobagento** server (all your data, through typed tools) and local browser servers: **playwright**, the visible Chrome the submitter fills forms in (with your logins), and hidden ones that never open a window: **finder1** to **finder3** for searching, **print** for the print check.
- `scripts/`: the local scripts the agents run (rendering, print checks, posting ingestion, URL fetching, and usage reporting). They are copies synced from the repository's `scripts/` with `python3 scripts/sync_plugin.py`.
- `hooks.json` and `hooks/`: the session-start check and Python environment (`setup_env.py`), the model enforcement check (`require_model.py`), and the per-agent tool, path, and print-check guard (`guard_mcp.py`).

Learn more about the hosted server, plans, and your account at https://jobagento.com.
