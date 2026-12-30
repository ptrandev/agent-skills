"""The threads of the local T3 Code, through its t3 command. The scripts in t3/bin share this file."""

import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from shutil import which

HOME = Path.home()
ORCHESTRATOR = HOME / ".herdr/orchestrator"
THREAD_FILE = ORCHESTRATOR / "t3-thread"
DIGEST = ORCHESTRATOR / "digest.md"  # t3-note owns it.
SENT = DIGEST.with_name("digest-sent")  # The time up to which Phillip got the results.
MARK = " [for Phillip]"  # In a line of the digest that the next summary carries.
ROUTINES = "routines"  # The title of the worker that gets the timers and the notices.
TIMERS = ORCHESTRATOR / "timers.md"
HEAD = "| name | when | repeat | to | prompt |"  # The first line of its table.
MOVED_FILE = ORCHESTRATOR / "t3-moved.json"  # {old Herdr address: name}, for `hc send t1ab`.
STATE = Path(os.environ.get("T3CODE_HOME", HOME / ".t3")) / "userdata/statev2.sqlite"


def local_env(name, default=""):
    """A value of local.env, the settings file of the herdr-* scripts."""
    env = Path(os.environ.get("HERDR_LOCAL_ENV", HOME / ".config/herdr-core/local.env"))
    return subprocess.run(["bash", "-c", '[ ! -f "$1" ] || . "$1"; printf %s "${!2:-$3}"', "_", env, name, default],
                          capture_output=True, text=True, check=True).stdout


def codex_worker_effort(model, effort):
    """Cap Astra worker effort at medium."""
    if model == "gpt-6.3-astra" and effort not in ("low", "medium"):
        return "medium"
    return effort


def limits():
    """The limit rules of Herdr. They stay in one place."""
    command = which("herdr-claude-usage")
    if not command:
        sys.exit("herdr-claude-usage is missing. Run herdr/install first.")
    sys.path.insert(0, str(Path(command).resolve().parents[1] / "lib"))
    import usage
    return usage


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
    """Return the active threads that agents started on another machine, with their field `stop` (logins.py), or [] when
    it does not answer."""
    try:
        result = subprocess.run(["hc", "exec", "--on", machine, "--timeout", "25", "--", "sh", "-c",
                                 "PATH=$HOME/.local/bin:$PATH exec python3 ~/.t3/setup/logins.py"],
                                capture_output=True, text=True, check=True, timeout=40)
        return [thread for thread in json.loads(result.stdout) if thread["createdBy"] == "agent"]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def rows(text):
    """Return (name, when, to, prompt) for each row of the table in timers.md."""
    if HEAD not in text.splitlines():
        raise ValueError(f"timers.md needs the header line {HEAD}")
    found = []
    for line in text.splitlines():
        cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line)]
        if len(cells) < 7 or cells[1] in ("", "name") or set(cells[1]) <= set("-: "):
            continue
        found.append((cells[1], cells[2], cells[4], "|".join(cells[5:-1])))
    names = [row[0] for row in found]
    if double := {name for name in names if names.count(name) > 1}:
        raise ValueError(f"two rows have the same name: {', '.join(sorted(double))}")
    return found


def digest():
    """Return the entries of the digest as (UTC time, "name: text")."""
    lines = DIGEST.read_text().splitlines() if DIGEST.is_file() else []
    return [tuple(line[2:].split(" ", 1)) for line in lines if line.startswith("- ") and " " in line[2:]]


def summary(entries, sent, due):
    """Return the lines for Phillip between the last summary and this one. Both times are UTC text."""
    return [f"- {rest.replace(MARK, '', 1)}" for when, rest in entries if sent <= when < due and MARK in rest.split(":")[0]]


def note(name, text, for_phillip=False):
    """Add a line to the digest, and drop the lines that are older than a week."""
    if not name or re.search(r"[:\s]", name):
        raise ValueError("the name of a timer or a worker has no space and no colon")
    now = datetime.now(timezone.utc)
    with DIGEST.with_name("digest.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        kept = [f"- {when} {rest}\n" for when, rest in digest() if when >= f"{now - timedelta(days=7):%Y-%m-%dT%H:%M:%SZ}"]
        new = DIGEST.with_suffix(".new")
        new.write_text("".join([*kept, f"- {now:%Y-%m-%dT%H:%M:%SZ} {name}{MARK * for_phillip}: {' '.join(text.split())}\n"]))
        new.replace(DIGEST)


def noted(name, since):
    """True when the digest has a line of this timer or worker since the UTC time, for example 2026-12-29T02:41:00Z."""
    return any(when >= since and re.split(r"[: ]", rest)[0] == name for when, rest in digest())


def wrote_since_its_run(thread, *readers):
    """True when a worker wrote to one of the threads `readers`, or to the digest, since its latest run started."""
    with sqlite3.connect(f"file:{STATE}?mode=ro", uri=True) as db:
        row = db.execute("select requested_at from orchestration_v2_projection_runs where run_id = ?",
                         (thread["latestRunId"],)).fetchone()
        if not row:
            return False
        return noted(thread["title"], row[0][:19]) or bool(db.execute(
            f"""select 1 from orchestration_v2_projection_messages
                where thread_id in ({", ".join("?" * len(readers))}) and created_at >= ?
                and (json_extract(payload_json, '$.senderThreadId') = ?
                     or (json_extract(payload_json, '$.text') like '[Herdr relay]%' || ? || '%'))
                limit 1""", (*readers, row[0], thread["threadId"], thread["title"])).fetchone())


def orchestrator():
    """Return the thread id of the orchestrator, or None when it does not run in T3 Code."""
    return THREAD_FILE.read_text().strip() if THREAD_FILE.is_file() else None


def for_worker(name, text):
    """A message that a script sends to a standing worker. Its session is fresh, so it needs its role."""
    return f"{text}\n\nYou are the worker `{name}` in a fresh session. Read ~/.t3/setup/routines.md before you act.\n" \
        f"Parent thread: {orchestrator()}. Write to it only in the cases that routines.md names."


def tell_routines(threads, text):
    """Give a notice to the worker `routines`. Without that worker, the orchestrator gets it."""
    found = next((thread["threadId"] for thread in threads if thread["title"] == ROUTINES), None)
    if found:
        t3("thread", "send", found, "--fresh", for_worker(ROUTINES, text))
    else:
        t3("thread", "send", orchestrator(), text)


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


def steer(thread, text):
    """Send a message that also reaches a thread in the middle of a turn. `t3 thread send` waits for the end of it."""
    key = f"herdr:{uuid.uuid4()}"
    call(["orchestration.dispatchCommand", {
        "type": "message.dispatch", "commandId": key, "messageId": key, "threadId": thread, "text": text,
        "attachments": [], "deliveryIntent": "auto", "dispatchMode": {"type": "start_immediately"},
        "createdBy": "agent", "creationSource": "server"}])

