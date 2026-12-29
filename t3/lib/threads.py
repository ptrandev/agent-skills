"""The threads of the local T3 Code, through its t3 command. The scripts in t3/bin share this file."""

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from shutil import which

HOME = Path.home()
ORCHESTRATOR = HOME / ".herdr/orchestrator"
THREAD_FILE = ORCHESTRATOR / "t3-thread"
MOVED_FILE = ORCHESTRATOR / "t3-moved.json"  # {old Herdr address: name}, for `hc send t1ab`.
STATE = Path(os.environ.get("T3CODE_HOME", HOME / ".t3")) / "userdata/statev2.sqlite"


def local_env(name, default=""):
    """A value of local.env, the settings file of the herdr-* scripts."""
    env = Path(os.environ.get("HERDR_LOCAL_ENV", HOME / ".config/herdr-core/local.env"))
    return subprocess.run(["bash", "-c", '[ ! -f "$1" ] || . "$1"; printf %s "${!2:-$3}"', "_", env, name, default],
                          capture_output=True, text=True, check=True).stdout


def limits():
    """The limit rules of Herdr, as (login, usage). They stay in one place."""
    command = which("herdr-claude-usage")
    if not command:
        sys.exit("herdr-claude-usage is missing. Run herdr/install first.")
    sys.path.insert(0, str(Path(command).resolve().parents[1] / "lib"))
    import login
    import usage
    return login, usage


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


def active_on(machine):
    """Return the active threads that agents started on another machine, or [] when it does not answer."""
    try:
        result = subprocess.run(["hc", "exec", "--on", machine, "--timeout", "25", "--", "sh", "-c",
                                 "PATH=$HOME/.local/bin:$PATH exec python3 ~/.t3/setup/threads.py"],
                                capture_output=True, text=True, check=True, timeout=40)
        return [thread for thread in json.loads(result.stdout) if thread["createdBy"] == "agent"]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def orchestrator():
    """Return the thread id of the orchestrator, or None when it does not run in T3 Code."""
    return THREAD_FILE.read_text().strip() if THREAD_FILE.is_file() else None


def moved():
    return json.loads(MOVED_FILE.read_text()) if MOVED_FILE.is_file() else {}


def call(*requests):
    """Send [tag, payload] requests to the T3 server, for what its command cannot do. Return the values."""
    token = t3("auth", "session", "issue", "--scope", "orchestration:read", "--scope", "orchestration:operate",
               "--ttl", "5m", "--label", "herdr-setup", "--token-only").strip()
    result = subprocess.run(["node", Path(__file__).with_name("rpc.mjs")], input=json.dumps(requests), text=True,
                            capture_output=True, timeout=120, env={**os.environ, "T3_TOKEN": token})
    if result.returncode:
        raise OSError(f"the call to T3 Code failed: {result.stderr.strip()[-500:]}")
    answers = json.loads(result.stdout)
    for (tag, _), answer in zip(requests, answers):
        if answer["_tag"] != "Success":
            raise OSError(f"{tag} failed: {json.dumps(answer)[:500]}")
    return [answer.get("value") for answer in answers]


if __name__ == "__main__":
    print(json.dumps(active()))
