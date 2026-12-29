"""t3-orchestrator: the start, the choice of the login, the move, and the reports about workers."""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scratch import HERDR, T3, ScratchHome

INSTANCES = {"ultra": "claudeAgent", "team": "claude_team", "chatgpt": "codex"}


def reading(week, window=0, reset=None):
    return {"used_percentage": week, "resets_at": None, "session_percentage": window, "session_resets_at": reset}


ROOM, NEARLY, FULL = reading(10), reading(96), reading(99)


class Decide(unittest.TestCase):
    """The real limit rules of Herdr, without a home folder."""

    @classmethod
    def setUpClass(cls):
        # The script looks in ~/.t3/setup for threads.py. The tests must not read the real one.
        with mock.patch.dict(os.environ, HOME="/nonexistent"), \
                mock.patch.object(sys, "path", [str(HERDR / "lib"), *sys.path]), \
                mock.patch.object(sys, "dont_write_bytecode", True), mock.patch.dict(sys.modules):
            for name, path in (("threads", T3 / "lib/threads.py"), ("inbox", T3 / "lib/inbox.py"), ("script", T3 / "bin/t3-orchestrator")):
                loader = importlib.machinery.SourceFileLoader(name, str(path))
                module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
                sys.modules[name] = module
                loader.exec_module(module)
            import login
            import usage
            cls.script, cls.rules = module, (login, usage)

    def check(self, cases):
        for name, ultra, team, codex, stopped, target, due in cases:
            with self.subTest(name=name, ultra=ultra, team=team, codex=codex, stopped=stopped):
                found = self.script.decide(name, ultra, team, lambda: codex, stopped, 1000, *self.rules)
                self.assertEqual(found[:2], (target, due), found[2])

    def test_ultra(self):
        self.check((
            ("ultra", ROOM, ROOM, True, False, None, False),
            ("ultra", ROOM, FULL, True, True, None, False),     # It stopped for another reason.
            ("ultra", NEARLY, ROOM, True, False, None, False),  # It uses the last percent of the week.
            ("ultra", NEARLY, ROOM, True, True, "team", True),
            ("ultra", FULL, ROOM, True, False, "team", True),
            ("ultra", FULL, FULL, True, False, "chatgpt", True),
            ("ultra", FULL, NEARLY, True, False, "chatgpt", True),
            ("ultra", FULL, FULL, False, False, None, False),
            ("ultra", FULL, FULL, False, True, None, False),
            ("ultra", FULL, None, True, False, None, False),
            ("ultra", None, ROOM, True, False, None, False),
            ("ultra", None, ROOM, True, True, "team", True),
            ("ultra", None, FULL, True, True, "chatgpt", True),
            ("ultra", None, None, True, True, None, False),
        ))

    def test_ultra_with_a_full_5_hour_window(self):
        self.check((
            ("ultra", reading(10, 99, 1000 + 3600), ROOM, True, False, "team", True),
            ("ultra", reading(10, 99, 1000 + 600), ROOM, True, False, None, False),  # It resets soon.
        ))

    def test_team(self):
        self.check((
            ("team", ROOM, ROOM, True, False, "ultra", False),
            ("team", ROOM, FULL, True, True, "ultra", False),
            ("team", NEARLY, ROOM, True, False, None, False),
            ("team", NEARLY, FULL, True, False, "ultra", True),
            ("team", FULL, ROOM, True, False, None, False),
            ("team", FULL, FULL, True, False, "chatgpt", True),
            ("team", FULL, FULL, False, False, None, False),
            ("team", FULL, None, True, True, "chatgpt", True),
            ("team", None, FULL, True, True, None, False),
            ("team", None, None, True, False, None, False),
        ))

    def test_chatgpt(self):
        self.check((
            ("chatgpt", ROOM, ROOM, True, False, "ultra", False),
            ("chatgpt", FULL, ROOM, True, False, "team", False),
            ("chatgpt", None, ROOM, True, False, "team", False),
            ("chatgpt", NEARLY, NEARLY, True, False, None, False),
            ("chatgpt", FULL, FULL, False, True, None, False),
            ("chatgpt", None, None, True, False, None, False),
        ))


class Orchestrator(ScratchHome):
    def setUp(self):
        super().setUp()
        self.folder = self.home / ".herdr/orchestrator"
        self.folder.mkdir(parents=True)
        self.handoff, self.state = self.folder / "t3-login-handoff.md", self.folder / "t3-state.json"
        self.thread_file = self.folder / "t3-thread"
        self.projects(("p-shop", self.home / "Git/shop", None), ("p-me", self.folder, None))
        self.stub_t3()
        # The script finds the limit rules through herdr-claude-usage. The readings come from its cache.
        shutil.copytree(HERDR / "lib", self.home / "herdr/lib", ignore=shutil.ignore_patterns("__pycache__"))
        self.write(self.home / "herdr/bin/herdr-claude-usage", "#!/bin/sh\nexit 9\n", 0o755)
        (self.stubs / "herdr-claude-usage").symlink_to(self.home / "herdr/bin/herdr-claude-usage")
        for name in ("claude", "codex", "hc", "systemctl"):
            self.stub(name, "exit 1")
        self.usage(ROOM, ROOM)
        self.phillip_wrote(datetime.now(timezone.utc))

    def phillip_wrote(self, when):
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute("delete from orchestration_v2_projection_messages where message_id = 'typed'")
            db.execute("insert into orchestration_v2_projection_messages values ('typed', 'me', 'r', 'user', ?, ?)",
                       (when.isoformat(), json.dumps({"text": "x", "createdBy": "user", "creationSource": "web"})))

    def usage(self, ultra, team):
        for name, usage in (("ultra", ultra), ("team", team)):
            self.write(self.home / f".cache/herdr/claude-usage-{name}.json", json.dumps({"at": time.time(), "usage": usage}))

    def codex(self, used):
        answer = {"id": 1, "result": {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {"usedPercent": used}}}}
        self.stub("codex", f"echo '{json.dumps(answer)}'; cat >/dev/null")

    def me(self, *workers, login="ultra", status="idle", quiet=600):
        self.thread_file.write_text("me\n")
        updated = datetime.fromtimestamp(time.time() - quiet, timezone.utc).isoformat().replace("+00:00", "Z")
        self.threads({"threadId": "me", "projectId": "p-me", "createdBy": "user", "status": status,
                      "providerInstanceId": INSTANCES[login], "updatedAt": updated}, *workers)

    def run_it(self, *args, exit_code=0):
        """Run the script. Return its output and each change that it made with t3."""
        result = self.run_script(T3 / "bin/t3-orchestrator", *args, exit_code=exit_code)
        return result.stdout + result.stderr, self.t3_calls("start", "send", "configure")

    def watch(self):
        return self.run_it("--watch")[1]

    def age_the_question(self, seconds):
        state = json.loads(self.state.read_text())
        state["asked"]["at"] -= seconds
        self.state.write_text(json.dumps(state))

    def check_move(self, calls, instance, handoff):
        configure, send = calls
        self.assertEqual(configure[:3], ["me", "--provider", instance])
        self.assertEqual(send[:2], ["me", "--fresh"])
        self.assertIn("Load the skill t3-orchestrator", send[2])
        self.assertEqual(str(self.handoff) in send[2], handoff)
        self.assertEqual(self.handoff.exists(), handoff)

    # The start

    def test_start_creates_the_thread_once(self):
        self.threads({"threadId": "other"})
        output, calls = self.run_it()
        self.assertEqual(self.thread_file.read_text(), "new\n")
        self.assertIn("link-new", output)
        (call,) = calls
        self.assertEqual(call[0], str(self.folder))
        self.assertEqual(call[2:], ["--title", "Orchestrator", "--provider", "claudeAgent", "--model", "claude-opus-5-6",
                                    "--option", "effort=medium"])
        output, calls = self.run_it()
        self.assertIn("already exists: link-new", output)
        self.assertEqual(calls, [])

    def test_start_on_chatgpt(self):
        self.threads({"threadId": "other"})
        (call,) = self.run_it("--login", "chatgpt")[1]
        self.assertEqual(call[4:], ["--provider", "codex", "--model", "gpt-6.2-sol", "--option", "reasoningEffort=medium"])

    def test_failed_start_leaves_no_thread_file(self):
        self.write(self.home / "t3-fails", "start")
        self.assertIn("T3 Code is not running", self.run_it(exit_code=1)[0])
        self.assertFalse(self.thread_file.exists())

    def test_watch_without_a_thread(self):
        output, calls = self.run_it("--watch", exit_code=1)
        self.assertIn("there is no orchestrator thread", output)
        self.assertEqual(calls, [])

    # The reports about workers

    def test_reports_each_event_once(self):
        failed, waits = {"threadId": "w1", "status": "failed"}, {"threadId": "w2", "waitingForInput": True}
        self.me(failed, waits, {"threadId": "w3"}, {"threadId": "w4", "status": "failed", "settled": True})
        calls = self.watch()
        self.assertEqual([call[0] for call in calls], ["me", "me"])  # There is no worker `routines`.
        self.assertIn("The worker w1 (w1) has the status failed", calls[0][1])
        self.assertIn("The worker w2 (w2) waits for an answer", calls[1][1])
        self.assertEqual(self.watch(), [])
        self.me({**failed, "latestRunId": "run-2"}, waits)
        (call,) = self.watch()
        self.assertIn("w1", call[1])
        self.assertEqual(self.watch(), [])

    def test_reports_a_laptop_worker(self):
        thread = {"threadId": "far", "title": "far", "status": "failed", "latestRunId": "r1", "waitingForInput": False}
        self.stub("hc", f"echo '{json.dumps([{**thread, 'createdBy': 'agent'}, {**thread, 'threadId': 'x', 'createdBy': 'system'}])}'")
        self.me()
        calls = self.watch()
        self.assertEqual(len(calls), 1)
        self.assertIn("(far)", calls[0][-1])
        self.assertEqual(self.watch(), [])

    def message(self, text, sender=None):
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute("insert into orchestration_v2_projection_runs (run_id, requested_at) values ('r2', '2026-01-02')")
            db.execute("insert into orchestration_v2_projection_messages (thread_id, created_at, payload_json) "
                       "values ('me', '2026-01-03', ?)",
                       (json.dumps({"text": text, "senderThreadId": sender}),))

    def test_reports_a_silent_end_once(self):
        old = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat().replace("+00:00", "Z")

        def workers(run, updated=old):
            self.me({"threadId": "w1", "projectId": "p-shop", "createdBy": "agent", "status": "completed",
                     "latestRunId": run, "updatedAt": updated})
        workers("r1")
        self.assertEqual(self.watch(), [])  # The first run only learns the state.
        workers("r2", datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        self.assertEqual(self.watch(), [])  # Too early.
        workers("r2")
        self.assertIn("ended a turn without a report: w1 (w1)", self.watch()[0][-1])
        self.assertEqual(self.watch(), [])

    def test_a_worker_that_wrote_is_not_silent(self):
        old = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat().replace("+00:00", "Z")
        self.me({"threadId": "w1", "projectId": "p-shop", "createdBy": "agent", "status": "completed",
                 "latestRunId": "r2", "updatedAt": old})
        self.state.write_text(json.dumps({"silent": {}}))
        self.message("done", sender="w1")
        self.assertEqual(self.watch(), [])

    def test_a_line_in_the_digest_is_a_report(self):
        old = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat().replace("+00:00", "Z")
        self.me({"threadId": "w1", "projectId": "p-shop", "status": "completed", "latestRunId": "r2", "updatedAt": old})
        self.state.write_text(json.dumps({"silent": {}}))
        self.message("other", sender="other")
        self.write(self.folder / "digest.md", "- 2026-01-01T05:00:00Z w1: from an older run\n")
        self.assertEqual(len(self.watch()), 1)
        self.state.write_text(json.dumps({"silent": {}}))
        self.write(self.folder / "digest.md", "- 2026-01-03T05:00:00Z w1 [for Phillip]: done\n")
        self.assertEqual(self.watch(), [])

    def test_a_better_login_waits_until_phillip_writes(self):
        self.me(login="team")
        self.phillip_wrote(datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(self.watch(), [])
        self.usage(ROOM, FULL)  # A full login does not wait.
        self.assertEqual(len(self.watch()), 1)

    def test_only_a_broken_routines_goes_to_the_orchestrator(self):
        routines = {"threadId": "r", "title": "routines", "projectId": "p-shop", "createdBy": "user"}
        self.me(routines, {"threadId": "w1", "status": "failed"}, {"threadId": "w2", "waitingForInput": True})
        failed, waits = self.watch()
        self.assertEqual((failed[:2], waits[:2]), (["r", "--fresh"], ["r", "--fresh"]))
        self.assertIn("The worker w1", failed[2])
        self.assertIn("\nParent thread: me.", failed[2])
        self.assertIn("A worker waits for an answer", waits[2])
        self.me({**routines, "status": "failed"})
        self.t3_calls()
        result = self.run_script(T3 / "bin/t3-orchestrator", "--watch")
        settle, broken = self.t3_calls("settle", "send")
        self.assertEqual((settle, broken[0]), (["r"], "me"), result.stdout)
        self.me({**routines, "threadId": "r2", "status": "failed"})
        (again,) = self.run_script(T3 / "bin/t3-orchestrator", "--watch") and self.t3_calls("settle", "send")
        self.assertIn("the second time in an hour", again[1])

    def test_ignores_own_and_user_threads(self):
        self.me({"threadId": "mine", "createdBy": "user", "status": "failed", "waitingForInput": True}, status="failed")
        self.assertEqual(self.watch(), [])

    def test_an_error_after_a_report_does_not_repeat_it(self):
        self.usage(FULL, ROOM)
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.handoff.write_text("new\n")
        self.me({"threadId": "w1", "status": "failed"})
        self.write(self.home / "t3-fails", "configure")
        report, failed_move = self.run_it("--watch", exit_code=1)[1]
        self.assertIn("The worker w1", report[1])
        self.assertIn("--provider", failed_move)
        (self.home / "t3-fails").unlink()
        self.check_move(self.watch(), "claude_team", handoff=True)

    def test_a_report_does_not_go_to_a_session_that_moves(self):
        self.me({"threadId": "w1", "status": "failed"}, status="failed")
        self.usage(NEARLY, ROOM)
        self.check_move(self.watch(), "claude_team", handoff=False)
        self.me({"threadId": "w1", "status": "failed"}, login="team", status="running")
        (call,) = self.watch()
        self.assertIn("[T3 watch] The worker w1", call[1])

    # The move

    def test_move_with_a_handoff(self):
        self.usage(FULL, ROOM)
        self.handoff.write_text("old\n")
        os.utime(self.handoff, (1, 1))
        self.me(status="running")
        self.assertEqual(self.watch(), [])
        self.me(quiet=0)
        (question,) = self.watch()
        self.assertIn(f"Write {self.handoff} now", question[1])
        self.assertIn("Admins of the Team organization", question[1])
        self.assertEqual(self.watch(), [])  # The old file does not count.
        self.handoff.write_text("new\n")
        self.me(status="running")
        self.assertEqual(self.watch(), [])
        self.me()
        self.check_move(self.watch(), "claude_team", handoff=True)
        self.assertNotIn("asked", json.loads(self.state.read_text()))

    def test_move_without_a_handoff_after_15_minutes(self):
        self.usage(FULL, ROOM)
        self.handoff.write_text("old\n")
        os.utime(self.handoff, (1, 1))
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.age_the_question(14 * 60)
        self.assertEqual(self.watch(), [])
        self.age_the_question(2 * 60)
        self.check_move(self.watch(), "claude_team", handoff=False)

    def test_stopped_session_moves_at_once(self):
        self.usage(NEARLY, ROOM)
        self.handoff.write_text("old\n")
        self.me(status="failed")
        self.check_move(self.watch(), "claude_team", handoff=False)

    def test_session_that_stops_after_its_handoff_keeps_it(self):
        self.usage(FULL, ROOM)
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.handoff.write_text("new\n")
        self.me(status="failed")
        self.check_move(self.watch(), "claude_team", handoff=True)

    def test_goes_back_only_when_quiet(self):
        self.me(login="team", quiet=60)
        self.assertEqual(self.watch(), [])
        self.me(login="team")
        (question,) = self.watch()
        self.assertIn("You move to the login ultra", question[1])
        self.assertNotIn("Admins", question[1])
        self.usage(FULL, ROOM)  # The reason is gone, so it stays.
        self.assertEqual(self.watch(), [])
        self.assertNotIn("asked", json.loads(self.state.read_text()))

    def test_chatgpt_only_with_room(self):
        self.usage(FULL, FULL)
        self.me(status="failed")
        self.codex(96)
        self.assertEqual(self.watch(), [])
        self.codex(20)
        self.check_move(self.watch(), "codex", handoff=False)

    def test_forced_move(self):
        self.me(status="running")
        self.assertEqual(self.run_it("--to", "team")[1], [])
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.handoff.write_text("new\n")
        self.check_move(self.watch(), "claude_team", handoff=True)
        self.me(login="team", quiet=0)
        self.assertEqual(self.watch(), [])

    def test_forced_move_to_the_same_login(self):
        self.me()
        self.assertEqual(self.run_it("--to", "ultra")[1], [])
        self.assertEqual(self.watch(), [])

    def test_interrupted_move_goes_on(self):
        """The login changed, but the fresh start failed. The next run repeats the move before any other message."""
        self.me({"threadId": "w1", "projectId": "p-shop", "createdBy": "agent", "status": "failed"}, login="team")
        self.state.write_text(json.dumps({"moving": {"target": "team", "reason": "ultra is full"}}))
        self.check_move(self.watch(), "claude_team", handoff=False)
        self.assertNotIn("moving", json.loads(self.state.read_text()))

    def test_dry_run_changes_nothing(self):
        self.usage(NEARLY, ROOM)
        self.handoff.write_text("old\n")
        self.me({"threadId": "w1", "status": "failed"}, status="failed")

        def files():
            return {path: path.read_bytes() for path in self.home.rglob("*")
                    if path.is_file() and "__pycache__" not in path.parts and path.name != "t3-calls"}
        before = files()
        output, calls = self.run_it("--dry-run")
        self.assertEqual(calls, [])
        self.assertIn("The worker w1", output)
        self.assertIn("on ultra, failed: move to team", output)
        self.assertEqual(files(), before)
