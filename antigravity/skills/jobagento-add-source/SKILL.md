---
name: jobagento-add-source
description: Add new facts to your ground-truth CV from a GitHub repo, a project website, or a local file (a CV section or a cover letter).
disable-model-invocation: true
---

Use the URL (GitHub repo or project website) or local file path the user provided. If none was provided, ask: "What would you like to add? A URL (GitHub repo, project website) or a local file path."

1. **Check the input:** a URL must parse; a file path must exist. Otherwise ask the user to clarify.
2. **Fetch model settings:** call `get_settings` once and keep `agent_models_antigravity["sourceUpdater"]`. Also note `plugin_root` (`JOBAGENTO_PLUGIN_ROOT` from `SessionStart`, or `../../` relative to this skill directory).
3. **Spawn `jobagento-source-updater`** with `invoke_subagent`, passing `Model: agent_models_antigravity["sourceUpdater"]`, `input`, and `plugin_root`.
4. It returns what it found, the changes it proposes, and its questions via `send_message`. **Save nothing until every question is answered**; relay the user's answers to the same agent via `send_message(Recipient: <conversationId>, Message: ...)` and let it update its proposal.
5. **Show the proposal** clearly: which sections change, what is added, what already exists and is skipped.
6. **Ask:** "Save these changes? (yes / no / edit)"
   - yes: send the same `jobagento-source-updater` the approval via `send_message`; it saves the changes.
   - no: discard.
   - edit: take the user's changes, show the proposal again, ask again.
7. Confirm what was saved. New facts apply from the next CV or letter written.
