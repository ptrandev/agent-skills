"""The inbox of the orchestrator. While Phillip is away, each message to its thread waits here, and wakes no model.

`t3-inbox --hook` calls hold() before each message reaches Claude. Every doubt lets the message through.
"""

import fcntl
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from threads import ORCHESTRATOR, STATE, THREAD_FILE, elsewhere, orchestrator

INBOX = ORCHESTRATOR / "inbox.jsonl"  # The open entries. t3-inbox --done moves them to HANDLED.
HANDLED = ORCHESTRATOR / "inbox-handled.jsonl"
AWAY = 20 * 60        # Phillip is away when his last message, and the turn that answered it, are older than this.
TURN = 5              # A younger turn can be the short one of another held message.
STALE = 12 * 3600     # A turn without an end that started before this is not a running turn.
KEEP = 30 * 86400
EMERGENCY = re.compile(r"(\[[^\]\n]*\]\s*)?EMERGENCY:")
LATE = ORCHESTRATOR.parent / "move/late-messages.jsonl"  # What came here after the work moved to the other machine.
# A login move needs both of its turns. t3-move wakes the orchestrator of the other machine.
MOVES = ("Automatic message from t3-orchestrator,", "Automatic message from t3-move,", "You moved to the login ")
MESSAGE = """select m.message_id, m.run_id, m.created_at, m.payload_json, t.title
             from orchestration_v2_projection_messages m left join orchestration_v2_projection_threads t
               on t.thread_id = json_extract(m.payload_json, '$.senderThreadId')
             where m.thread_id = ? and m.role = 'user' order by m.created_at desc limit 200"""
TYPED = """json_extract(payload_json, '$.createdBy') = 'user' and json_extract(payload_json, '$.creationSource') <> 'server'
           and json_extract(payload_json, '$.scheduledTaskId') is null"""


def seconds(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def connect():
    return sqlite3.connect(f"file:{STATE}?mode=ro", uri=True, timeout=2)


def find(db, thread, session, prompt):
    """Return the message of this thread that has the text of the prompt, or None.

    T3 Code puts a line in front of the text of an agent. The end of a background command has its own text for Claude.
    """
    if prompt.startswith("<task-notification>"):
        ours = db.execute("""select 1 from orchestration_v2_projection_provider_threads where thread_id = ?
                             and json_extract(payload_json, '$.nativeThreadRef.nativeId') = ?""", (thread, session)).fetchone()
        return {"id": None, "run": None, "from": "a background command", "thread": thread, "text": prompt,
                "typed": False, "machine": True} if ours else None
    for key, run, _, payload, title in db.execute(MESSAGE, (thread,)):
        message = json.loads(payload)
        text = message["text"].strip()
        if prompt.strip() != text and not (text and prompt.startswith("[T3 Code:") and prompt.strip().endswith(f"\n\n{text}")):
            continue
        by, source, task = message.get("createdBy"), message.get("creationSource"), message.get("scheduledTaskId")
        agent = source == "mcp" or bool(message.get("notification"))
        return {"id": key, "run": run, "thread": message.get("senderThreadId"), "text": message["text"],
                "from": title or (f"the timer {task}" if task else "a script" if agent else "hc send"),
                "typed": by == "user" and source != "server" and not task,
                "machine": agent or bool(task) or key.startswith("herdr:")}
    return None


def away(db, thread, now):
    """True when the orchestrator is idle, and Phillip wrote nothing for a while."""
    for (started,) in db.execute("""select json_extract(payload_json, '$.startedAt') from orchestration_v2_projection_runs
                                    where thread_id = ? and completed_at is null""", (thread,)):
        if started and TURN < now - seconds(started) < STALE:
            return False
    last = db.execute(f"""select m.created_at, r.completed_at from orchestration_v2_projection_messages m
                          left join orchestration_v2_projection_runs r on r.run_id = m.run_id
                          where m.message_id = (select message_id from orchestration_v2_projection_messages
                            where thread_id = ? and role = 'user' and {TYPED} order by created_at desc limit 1)""",
                      (thread,)).fetchone()
    return not last or now - max(seconds(when) for when in last if when) >= AWAY


def phillip_is_away():
    """The same for the scripts. False when T3 Code gives no answer."""
    try:
        with connect() as db:
            return away(db, orchestrator(), time.time())
    except (OSError, sqlite3.Error):
        return False


@contextmanager
def locked():
    with INBOX.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []


def entries():
    """The open entries, the oldest first."""
    return read(INBOX)


def write(path, items):
    new = path.with_suffix(".new")
    with new.open("w") as file:
        new.chmod(0o600)
        file.writelines(json.dumps(item, ensure_ascii=False) + "\n" for item in items)
        file.flush()
        os.fsync(file.fileno())
    new.replace(path)


def add(message):
    """Put a message in the inbox. The same message comes in once."""
    with locked():
        items = entries()
        if message["id"] and any(item["id"] == message["id"] for item in items):
            return
        text = message["text"]
        write(INBOX, [*items, {
            "n": max((item["n"] for item in [*items, *read(HANDLED)[-1:]]), default=0) + 1,
            "at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}", "id": message["id"], "from": message["from"],
            "thread": message["thread"], "asks": "DECISION FOR PHILLIP" in text or bool(re.search(r"\?(\s|$)", text)),
            "text": text}])


def done(last):
    """Move the entries up to this number to the history. Return how many."""
    with locked():
        items = entries()
        moved = [item for item in items if item["n"] <= last]
        if moved:
            now = datetime.now(timezone.utc)
            old = [item for item in read(HANDLED) if now.timestamp() - seconds(item["at"]) < KEEP]
            write(HANDLED, [*old, *({**item, "handled": f"{now:%Y-%m-%dT%H:%M:%SZ}"} for item in moved)])
            write(INBOX, [item for item in items if item["n"] > last])
        return len(moved)


def hold(prompt, session):
    """Decide about a message that is on its way to Claude. Return the answer of the hook, or None to let it through."""
    other = elsewhere()
    thread = THREAD_FILE.read_text().strip() if THREAD_FILE.is_file() else None
    if not thread:
        return None
    with connect() as db:
        for wait in (0, 0.2, 0.5, 1):  # The message can reach Claude before the database.
            time.sleep(wait)
            if message := find(db, thread, session, prompt):
                break
        else:
            return None
        if other:
            if message["typed"]:
                return None
            LATE.parent.mkdir(parents=True, exist_ok=True)
            write(LATE, [*read(LATE), {"at": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}", "from": message["from"], "text": message["text"]}])
            return {"decision": "block", "reason": f"The work is on the {other}. This message waits in {LATE} until it comes back."}
        if message["typed"]:
            items = entries()
            if not items:
                return None
            asks = sum(item["asks"] for item in items)
            return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
                    f"The inbox holds {len(items)} messages from the time when Phillip was away, {asks} of them with a question. "
                    "Run `t3-inbox` once before you answer him. The part \"Inbox\" of the skill t3-orchestrator owns the rest."}}
        if not message["machine"] or EMERGENCY.match(message["text"]) or message["text"].startswith(MOVES) \
                or not away(db, thread, time.time()):
            return None
    add(message)
    return {"decision": "block", "reason": "Phillip is away, so this message waits in the inbox. It is not lost.",
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}}
