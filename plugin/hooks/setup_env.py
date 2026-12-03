#!/usr/bin/env python3
"""Make sure this computer can build and print documents for the jobagento plugin.

The build script needs Python with Jinja2. It gets its own virtual
environment in the plugin's data folder, made once and kept across plugin
updates, so nothing is installed into the user's own Python. On Claude Code,
it prints nothing when all is well; otherwise one short note per missing tool.
On Antigravity, it outputs strict SessionStart injectSteps JSON with the
resolved plugin root and data paths plus any missing-tool notes.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CHROMES = [
    "google-chrome",
    "chrome",
    "chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]


def has_jinja(python: Path) -> bool:
    return python.is_file() and subprocess.run(
        [str(python), "-c", "import jinja2"], capture_output=True
    ).returncode == 0


def prepare_venv(data: Path) -> str | None:
    """Create the venv with Jinja2 if it isn't there yet. Returns a note on failure."""
    venv = data / "venv"
    if has_jinja(venv / "bin" / "python"):
        return None
    data.mkdir(parents=True, exist_ok=True)
    lock_path = data / ".venv.lock"
    with lock_path.open("w") as lockf:
        fcntl.flock(lockf.fileno(), fcntl.LOCK_EX)
        if has_jinja(venv / "bin" / "python"):
            return None
        log = data / "setup.log"
        with log.open("w") as out:
            for step in (
                [sys.executable, "-m", "venv", str(venv)],
                [str(venv / "bin" / "pip"), "install", "--quiet", "--disable-pip-version-check", "jinja2>=3.1"],
            ):
                if subprocess.run(step, stdout=out, stderr=out).returncode != 0:
                    return f"Could not prepare the job-app Python environment (see {log})."
    return None


def resolve_data_dir(is_agy: bool) -> Path:
    if is_agy:
        raw = os.environ.get("PLUGIN_DATA") or str(Path.home() / ".local" / "share" / "jobagento")
    else:
        raw = (
            os.environ.get("CLAUDE_PLUGIN_DATA")
            or os.environ.get("PLUGIN_DATA")
            or str(Path.home() / ".local" / "share" / "jobagento")
        )
    return Path(raw).expanduser()


def resolve_plugin_root() -> Path:
    raw = (
        os.environ.get("PLUGIN_ROOT")
        or os.environ.get("CLAUDE_PLUGIN_ROOT")
        or str(Path(__file__).resolve().parent.parent)
    )
    return Path(raw).expanduser()


def read_stdin_event() -> dict:
    try:
        raw = sys.stdin.read().strip()
    except OSError:
        return {}
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def is_antigravity_env(event: dict) -> bool:
    if event.get("hookEventName") == "SessionStart":
        return True
    has_agy_env = bool(os.environ.get("PLUGIN_ROOT") or os.environ.get("PLUGIN_DATA"))
    return has_agy_env and not os.environ.get("CLAUDE_PLUGIN_DATA")


def collect_notes(data_dir: Path) -> list[str]:
    notes = []
    note = prepare_venv(data_dir)
    if note:
        notes.append(note)

    for tool in ("pdfinfo", "pdftotext"):
        if not shutil.which(tool):
            notes.append(f"{tool} is missing: install poppler (macOS: brew install poppler, Debian/Ubuntu: apt install poppler-utils).")

    if not any(shutil.which(c) or os.access(c, os.X_OK) for c in CHROMES):
        notes.append("Google Chrome is missing: the job-app builder prints with it, and the submitter fills forms in it.")
    if not shutil.which("npx"):
        notes.append("Node.js (npx) is missing: the browser tools need it.")
    return notes


def main() -> None:
    event = read_stdin_event()
    is_agy = is_antigravity_env(event)
    data_dir = resolve_data_dir(is_agy)
    notes = collect_notes(data_dir)

    if is_agy:
        plugin_root = resolve_plugin_root()
        lines = [
            f"JOBAGENTO_PLUGIN_ROOT={plugin_root}",
            f"JOBAGENTO_PLUGIN_DATA={data_dir}",
        ]
        if notes:
            lines.append("jobagento plugin setup notes:")
            lines.extend(f"- {n}" for n in notes)
        print(json.dumps({
            "injectSteps": [
                {"systemMessage": {"systemMessage": "\n".join(lines)}}
            ]
        }))
        return

    if notes:
        print("jobagento plugin setup notes:")
        for n in notes:
            print(f"- {n}")


if __name__ == "__main__":
    main()
