"""The logins of the threads: which one has room, which one is next, and which messages a usage limit stopped.

The order is team, ultra, ChatGPT, for the orchestrator and every worker. The limits are in herdr/lib/usage.py.
"""

import fcntl
import json
import re
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

from threads import ORCHESTRATOR, ROUTINES, STATE, TIMERS, active, call, limits, rows, show, t3

INSTANCES = {"team": "claude_team", "ultra": "claudeAgent", "chatgpt": "codex"}
ORDER = tuple(INSTANCES)
STATE_FILE = ORCHESTRATOR / "t3-takeover.json"
PINS = ORCHESTRATOR / "t3-pins.json"  # {name of a worker: the login that Phillip or its task needs}
BUSY = ("preparing", "starting", "running", "waiting", "queued")
READING_SECONDS = 240
NO_RESET = 3600  # A limit without a reset time counts for this long.
RESUME = 10 * 60  # T3 Code continues a thread after the reset. After this time, our scripts do it.
REPLACE = 3600  # The worker `routines` gets a new thread at most this often.
OLDEST = timedelta(days=3)
MOVED = re.compile(r"You are the worker `[^`]+`\. You continue the work|You moved to the login |Automatic message from t3-orchestrator,")
# A run with only these items did no work. T3 Code ends such a run as "completed", also at a full login.
NO_WORK = ("notification", "checkpoint", "system_notice", "user_message", "error")


def login_of(thread):
    return next((name for name, instance in INSTANCES.items() if instance == thread["providerInstanceId"]), None)


def seconds(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def load(path=STATE_FILE):
    return json.loads(path.read_text()) if path.is_file() else {}


def save(state, path=STATE_FILE):
    new = path.with_suffix(".new")
    new.write_text(json.dumps(state, indent=2) + "\n")
    new.replace(path)


def pin(name, login):
    """Remember that this worker must stay on its login. None takes that back."""
    ORCHESTRATOR.mkdir(parents=True, exist_ok=True)
    with PINS.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pins = load(PINS)
        if pins.get(name) != login:
            pins[name] = login
            save({key: value for key, value in pins.items() if value}, PINS)


def standing():
    """The titles of the workers that get each message in a fresh session, because a row of timers.md names them."""
    try:
        names = {to for _, _, to, _ in rows(TIMERS.read_text())}
    except (OSError, ValueError):  # t3-timers reports a broken table. It must not stop a move.
        names = set()
    return (names | {ROUTINES}) - {"orchestrator"}


class Room:
    """The limits. It reads each one at most once, and only when it is needed."""

    def __init__(self):
        self.usage = limits()
        self.known, self.stopped = {}, {}  # `stopped`: {login: the reset of its limit}

    def proof(self, stop):
        """A limit stopped a run on this login. That is surer than a reading, which can be some minutes old."""
        if stop["login"] and stop["reset"] > time.time():
            self.stopped[stop["login"]] = max(stop["reset"], self.stopped.get(stop["login"], 0))

    def read(self, name):
        if name not in self.known:
            self.known[name] = self.usage.codex_room() if name == "chatgpt" \
                else self.usage.recent_usage(name, 0 if name in self.stopped else READING_SECONDS)
        return self.known[name]

    def has(self, name):
        """True when work can start on this login."""
        reading = self.read(name)
        if name in self.stopped or not reading:
            return False
        return reading[0] if name == "chatgpt" else self.usage.has_room(reading, name)

    def full(self, name):
        """True only when a limit is known to be full."""
        reading = self.read(name)
        if name in self.stopped:
            return True
        if name == "chatgpt":
            return not reading[0] and "(full)" in reading[1]
        return bool(reading) and not self.usage.has_room(reading, name)

    def must_leave(self, name):
        """True when the orchestrator must leave this login before the limit stops it."""
        if name in self.stopped or name == "chatgpt":
            return self.full(name)
        reading = self.read(name)
        return bool(reading) and self.usage.must_leave(reading, name, time.time())

    def next(self, current, sure=False):
        """The first other login with room, or None. `sure`: do not pass over a login whose limit cannot be read."""
        for name in ORDER:
            if name != current and self.has(name):
                return name
            if sure and name != current and not self.full(name):
                return None
        return None

    def better(self, current):
        """The first login before the current one that has clear room again, or None."""
        for name in ORDER[:ORDER.index(current)]:
            reading = self.read(name)
            if name not in self.stopped and reading and self.usage.has_clear_room(reading, name):
                return name
        return None


def connect():
    return sqlite3.connect(f"file:{STATE}?mode=ro", uri=True, timeout=5)


def runs_of(db, thread):
    """The runs of the last days, in the order of their end, as (id, payload, failure or None, True when it did work)."""
    since = f"{datetime.now(timezone.utc) - OLDEST:%Y-%m-%dT%H:%M:%S}"
    marks = ", ".join("?" * len(NO_WORK))
    for key, payload, failure, worked in db.execute(
            f"""select r.run_id, r.payload_json,
                  (select json_extract(i.payload_json, '$.failure') from orchestration_v2_projection_turn_items i
                   where i.run_id = r.run_id and i.type = 'error' limit 1),
                  exists (select 1 from orchestration_v2_projection_turn_items i
                          where i.run_id = r.run_id and i.type not in ({marks}))
                from orchestration_v2_projection_runs r where r.thread_id = ? and r.requested_at >= ?
                order by coalesce(r.completed_at, '9999'), r.requested_at""", (*NO_WORK, thread, since)):
        yield key, json.loads(payload), json.loads(failure) if failure else None, bool(worked)


def stop_of(db, thread, fresh, state):
    """What a limit stopped in this thread and nothing continued, or None: {runs, login, reset, at, since}. `since` is the
    first stop, and `at` is the last one. The login and the reset are None when t3-takeover ended the runs itself.

    `fresh`: each message of this thread has its own session, so a later run does not continue an older one.
    """
    ended = state.get("ended", [])  # Runs that t3-takeover ended itself.
    found = []
    for key, run, failure, worked in runs_of(db, thread):
        limit = run["status"] == "failed" and (failure or {}).get("class") == "usage_limit"
        if limit or key in ended:
            found.append((key, run, failure or {}))
        elif run["status"] in ("completed", "running", "waiting") and (worked or run["status"] != "completed"):
            found = [item for item in found if fresh and item[1].get("providerThreadId") != run.get("providerThreadId")]
    found = [item for item in found if item[0] not in state.get("carried", [])]
    if not found:
        return None
    _, run, failure = next((item for item in reversed(found) if item[2].get("class") == "usage_limit"), found[-1])
    names = {instance: name for name, instance in INSTANCES.items()}
    ends = [item[1]["completedAt"] for item in found if item[1].get("completedAt")]
    at, since = (seconds(max(ends)), seconds(min(ends))) if ends else (time.time(), time.time())
    reset = seconds(failure["resetAt"]) if failure.get("resetAt") else at + NO_RESET
    return {"runs": [key for key, *_ in found], "login": names.get(run["providerInstanceId"]) if failure else None,
            "reset": reset if failure else None, "at": at, "since": since}


def is_over(stop, wait=0):
    """True when the limit of this stop had its reset, at least `wait` seconds ago."""
    return not stop["reset"] or stop["reset"] + wait <= time.time()


def with_stops(threads, state=None):
    """Add the field `stop` to each thread."""
    state, fresh = load() if state is None else state, standing()
    with connect() as db:
        return [{**thread, "stop": stop_of(db, thread["threadId"], thread["title"] in fresh, state)} for thread in threads]


def messages_of(runs):
    """The messages that started these runs, the oldest first: {run, text, from, typed}. A message of a move is left out."""
    found = []
    with connect() as db:
        for key in runs:
            row = db.execute(
                """select m.payload_json, m.created_at, t.title from orchestration_v2_projection_runs r
                   join orchestration_v2_projection_messages m on m.message_id = json_extract(r.payload_json, '$.userMessageId')
                   left join orchestration_v2_projection_threads t on t.thread_id = json_extract(m.payload_json, '$.senderThreadId')
                   where r.run_id = ?""", (key,)).fetchone()
            message = json.loads(row[0]) if row else None
            if not message or MOVED.match(message["text"]):
                continue
            typed = message.get("createdBy") == "user" and message.get("creationSource") != "server" \
                and not message.get("scheduledTaskId")
            text = message["text"]
            if files := message.get("attachments"):
                text += f"\n(It had {len(files)} attached files, which are not here.)"
            found.append({"run": key, "text": text, "typed": typed, "at": row[1],
                          "from": "Phillip" if typed else row[2] or "T3 Code or a script"})
    return sorted(found, key=lambda message: message["at"])


def quoted(messages):
    """The text that gives these messages to the next session."""
    if not messages:
        return ""
    return "\n\nThe session before you got these messages, and a full login stopped it before the answer. Do what each one " \
        "still needs, the oldest first:" + "".join(
            f"\n\n--- From {message['from']}, {message['at'][:16]}Z:\n{message['text']}" for message in messages)


def command(kind, thread, **more):
    call(["orchestration.dispatchCommand", {"type": kind, "commandId": f"herdr:{uuid.uuid4()}", "threadId": thread, **more}])


def replace_routines(thread, state):
    """Settle the thread of `routines`, so that t3-timers starts a new one. t3-takeover sends the messages without an answer
    to the new one. Return False when the last one is less than an hour old: a third one would have the same fault.

    `state` is the one of t3-takeover. The caller holds its lock.
    """
    if time.time() - state.get("replaced", 0) < REPLACE:
        return False
    key = thread["threadId"]
    try:
        command("thread.stop", key, reason="a new thread replaces this one")
    except (OSError, ValueError, subprocess.SubprocessError) as error:  # The new thread matters more than a clean end of the old one.
        print(f"the tasks of the old {ROUTINES} did not end: {error}")
    t3("thread", "settle", key)
    job = state.get("moving", {}).pop(key, {})
    runs = [*state.get("left", []), *job.get("runs", []), *(thread.get("stop") or {}).get("runs", [])]
    state["left"], state["replaced"] = list(dict.fromkeys(runs)), time.time()
    save(state)
    return True


def end_runs(thread, reason, record):
    """Cancel the messages that wait in the thread, and end its turn. T3 Code would give them the old conversation.

    `record` gets each run before it ends, so that a crash loses no message.
    """
    with connect() as db:
        waiting = [key for key, run, *_ in runs_of(db, thread) if run["status"] == "queued"]
    for key in waiting:
        record(key)
        command("queued-run.cancel", thread, runId=key)
    now = show(thread)
    if now["status"] not in BUSY or not now.get("activeRunId"):
        return
    record(now["activeRunId"])
    command("run.interrupt", thread, runId=now["activeRunId"], reason=reason)
    for _ in range(20):
        time.sleep(1)
        if show(thread)["status"] not in BUSY:
            return
    raise OSError(f"the turn of {thread} did not end")


if __name__ == "__main__":
    print(json.dumps(with_stops(active())))
