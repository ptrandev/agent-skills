"""The threads of the local T3 Code, through its t3 command. The scripts in t3/bin share this file."""

import json
import os
import sqlite3
import subprocess
from pathlib import Path

HOME = Path.home()
ORCHESTRATOR = HOME / ".herdr/orchestrator"
THREAD_FILE = ORCHESTRATOR / "t3-thread"
STATE = Path(os.environ.get("T3CODE_HOME", HOME / ".t3")) / "userdata/statev2.sqlite"


def t3(*args, timeout=60):
    """Run a t3 command. It raises CalledProcessError when T3 Code does not answer."""
    return subprocess.run(["t3", *args], capture_output=True, text=True, check=True, timeout=timeout).stdout


def projects():
    """Return {folder: project id} for each project."""
    with sqlite3.connect(f"file:{STATE}?mode=ro", uri=True) as db:
        return dict(db.execute("select workspace_root, project_id from projection_projects where deleted_at is null"))


def show(thread):
    """Return one thread. It has more fields than an entry of active()."""
    data = json.loads(t3("thread", "show", thread, "--messages", "1", "--json"))
    return {**data["thread"], "error": data.get("error")}


def active():
    """Return each thread that is not settled."""
    found = []
    for project in projects().values():
        found += [entry for entry in json.loads(t3("thread", "list", "--project", project, "--json"))
                  if not entry["settled"]]
    return found
