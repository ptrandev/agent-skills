"""A temporary home folder for the t3 scripts, with stand-ins for t3 and the herdr-* commands."""

import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

T3 = Path(__file__).resolve().parents[1]
HERDR = T3.parent / "herdr"

# It answers from t3-threads.json, adds each call to t3-calls, and fails for a command that t3-fails names.
T3_STUB = """#!/usr/bin/env python3
import json, pathlib, sys
home, args = pathlib.Path(__file__).resolve().parents[1], sys.argv[1:]
with (home / "t3-calls").open("a") as calls:
    calls.write(json.dumps(args) + "\\n")
fails, store = home / "t3-fails", home / "t3-threads.json"
if fails.exists() and args[1] in fails.read_text().split():
    sys.exit("T3 Code is not running")
threads = json.loads(store.read_text())
if args[1] == "list":
    print(json.dumps([thread for thread in threads if thread["projectId"] == args[args.index("--project") + 1]]))
elif args[1] == "show":
    print(json.dumps({"thread": next(thread for thread in threads if thread["threadId"] == args[2])}))
elif args[1] == "start":
    threads.append({**threads[0], "threadId": "new", "title": "Orchestrator", "link": "link-new"})
    store.write_text(json.dumps(threads))
    print("Started thread new")
"""


class ScratchHome(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="t3-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name).resolve() / "home"
        self.stubs = self.home / "stub-bin"
        self.stubs.mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("HC_", "HERDR_", "T3", "XDG_", "CLAUDE", "CODEX", "GIT_"))}
        self.env.update(HOME=str(self.home), PATH=f"{self.stubs}:{self.env['PATH']}",
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")

        (self.home / ".t3/setup").mkdir(parents=True)
        for name in ("threads.py", "logins.py", "inbox.py"):
            shutil.copyfile(T3 / "lib" / name, self.home / ".t3/setup" / name)

    def write(self, path, text, mode=0o644):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        return path

    def stub(self, name, body):
        self.write(self.stubs / name, f"#!/usr/bin/env bash\n{body}\n", 0o755)

    def projects(self, *rows):
        """Create the database of T3 Code. A row is (project id, folder, the time of its deletion or None)."""
        state = self.home / ".t3/userdata/statev2.sqlite"
        state.parent.mkdir(parents=True)
        db = sqlite3.connect(state)
        db.execute("create table projection_projects (project_id, workspace_root, deleted_at)")
        db.executemany("insert into projection_projects values (?, ?, ?)",
                       [(name, str(folder), deleted) for name, folder, deleted in rows])
        for table, columns in (("messages", "message_id, thread_id, run_id, role, created_at, payload_json"),
                               ("runs", "run_id, thread_id, requested_at, completed_at, payload_json"),
                               ("turn_items", "run_id, type, payload_json"),
                               ("threads", "thread_id, title"), ("provider_threads", "thread_id, payload_json")):
            db.execute(f"create table orchestration_v2_projection_{table} ({columns})")
        db.commit()
        db.close()

    def run_of(self, thread, number, status, instance, text=None, minutes=10, reset=None, session=None, **message):
        """Add a run of a thread to the database. `reset` makes it a stop at a usage limit, with the reset in so many minutes."""
        def when(ago):
            return f"{datetime.now(timezone.utc) - timedelta(minutes=ago):%Y-%m-%dT%H:%M:%S.000Z}"
        key = f"{thread}-{number}"
        done = None if status in ("running", "queued") else when(minutes)
        run = {"status": status, "providerInstanceId": instance, "userMessageId": f"m-{key}", "completedAt": done,
               "providerThreadId": session or f"session-{key}"}
        items = [("user_message", {})] + [("assistant_message", {})] * (status == "completed" and text != "")
        if reset is not None:
            items.append(("error", {"failure": {"class": "usage_limit", "resetAt": when(-reset)}}))
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute("insert into orchestration_v2_projection_runs values (?, ?, ?, ?, ?)",
                       (key, thread, when(minutes + 1), done, json.dumps(run)))
            db.execute("insert into orchestration_v2_projection_messages values (?, ?, ?, 'user', ?, ?)",
                       (f"m-{key}", thread, key, when(minutes + 1),
                        json.dumps({"text": text or f"text {number}", "createdBy": "agent", "creationSource": "mcp", **message})))
            db.executemany("insert into orchestration_v2_projection_turn_items values (?, ?, ?)",
                           [(key, kind, json.dumps(item)) for kind, item in items])
        return key

    def stub_rpc(self):
        """A stand-in for the server of T3 Code. rpc_calls() returns the commands that it got."""
        self.stub("node", f'cat >>"{self.home}/rpc"; echo >>"{self.home}/rpc"; echo \'[{{"_tag":"Success"}}]\'')

    def rpc_calls(self):
        path = self.home / "rpc"
        calls = [json.loads(line)[0][1] for line in path.read_text().splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return [(call["type"], call.get("runId", call["threadId"])) for call in calls]

    def stub_t3(self):
        self.write(self.stubs / "t3", T3_STUB, 0o755)
        self.threads()

    def threads(self, *threads):
        """Set the threads of the stand-in for t3. Each one gives only the fields that matter to the test."""
        self.write(self.home / "t3-threads.json", json.dumps([
            {"projectId": "p-shop", "title": thread["threadId"], "status": "idle", "settled": False,
             "createdBy": "agent", "waitingForInput": False, "latestRunId": "run-1", "updatedAt": "2026-01-01T00:00:00Z", "worktreePath": None,
             "link": f"link-{thread['threadId']}", **thread} for thread in threads]))

    def t3_calls(self, *kinds):
        """Return the calls of t3 since the last look, but only those of the given kinds."""
        path = self.home / "t3-calls"
        calls = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return [call[2:] for call in calls if call[1] in kinds]

    def run_script(self, *command, exit_code=0):
        result = subprocess.run([str(part) for part in command], env=self.env, cwd=self.home,
                                stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        return result
