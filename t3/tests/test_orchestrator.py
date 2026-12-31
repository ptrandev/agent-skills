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
            for name, path in (("threads", T3 / "lib/threads.py"), ("logins", T3 / "lib/logins.py"), ("inbox", T3 / "lib/inbox.py"), ("script", T3 / "bin/t3-orchestrator")):
                loader = importlib.machinery.SourceFileLoader(name, str(path))
                module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
                sys.modules[name] = module
                loader.exec_module(module)
            import usage
            cls.script, cls.logins, cls.rules = module, sys.modules["logins"], usage

    def check(self, cases):
        for name, team, ultra, codex, stopped, target, due in cases:
            with self.subTest(name=name, team=team, ultra=ultra, codex=codex, stopped=stopped):
                with mock.patch.object(self.logins, "limits", lambda: self.rules):
                    room = self.logins.Room()
                room.known = {"team": team, "ultra": ultra, "chatgpt": (codex, "chatgpt: read" + " (full)" * (not codex))}
                if stopped:
                    room.stopped[name] = time.time() + 3600
                found = self.script.decide(name, room, stopped)
                self.assertEqual(found[:2], (target, due), found[2])

    def test_team(self):
        soon, late = time.time() + 600, time.time() + 3600
        self.check((
            ("team", ROOM, ROOM, True, False, None, False),
            ("team", reading(94), ROOM, True, False, None, False),
            ("team", reading(95), ROOM, True, False, "ultra", True),
            ("team", reading(95), reading(90), True, False, "chatgpt", True),  # The reserve of ultra.
            ("team", FULL, FULL, False, False, None, False),
            ("team", FULL, None, True, False, None, False),      # An unknown limit is no proof.
            ("team", FULL, None, True, True, "chatgpt", True),   # A stop is, so the work goes on.
            ("team", None, ROOM, True, False, None, False),
            ("team", None, ROOM, True, True, "ultra", True),
            ("team", None, None, True, True, "chatgpt", True),
            ("team", reading(10, 95, late), ROOM, True, False, "ultra", True),
            ("team", reading(10, 99, soon), ROOM, True, False, None, False),  # It resets soon, and it still works.
            ("team", reading(10, 100, soon), FULL, True, True, "chatgpt", True),
        ))

    def test_ultra(self):
        self.check((
            ("ultra", ROOM, ROOM, True, False, "team", False),
            ("ultra", ROOM, reading(90), True, False, "team", True),
            ("ultra", reading(85), reading(89), True, False, None, False),  # Team has room, but not clear room.
            ("ultra", reading(94), FULL, True, False, "team", True),
            ("ultra", FULL, FULL, True, False, "chatgpt", True),
            ("ultra", FULL, FULL, False, True, None, False),
            ("ultra", None, ROOM, True, False, None, False),
        ))

    def test_chatgpt(self):
        self.check((
            ("chatgpt", ROOM, ROOM, True, False, "team", False),
            ("chatgpt", FULL, ROOM, True, False, "ultra", False),
            ("chatgpt", NEARLY, NEARLY, True, False, None, False),
            ("chatgpt", None, None, True, False, None, False),
            ("chatgpt", FULL, ROOM, False, False, "ultra", True),
            ("chatgpt", FULL, FULL, False, False, "team", True),  # Only ChatGPT takes paid credits.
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
        self.stub_rpc()
        self.usage(ROOM, ROOM)
        self.phillip_wrote(datetime.now(timezone.utc))

    def phillip_wrote(self, when):
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute("delete from orchestration_v2_projection_messages where message_id = 'typed'")
            db.execute("insert into orchestration_v2_projection_messages values ('typed', 'me', 'r', 'user', ?, ?)",
                       (when.isoformat(), json.dumps({"text": "x", "createdBy": "user", "creationSource": "web"})))

    def usage(self, team, ultra):
        for name, usage in (("team", team), ("ultra", ultra)):
            self.write(self.home / f".cache/herdr/claude-usage-{name}.json", json.dumps({"at": time.time(), "usage": usage}))

    def codex(self, used):
        answer = {"id": 1, "result": {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {"usedPercent": used}}}}
        self.stub("codex", f"echo '{json.dumps(answer)}'; cat >/dev/null")

    def me(self, *workers, login="team", status="idle", quiet=600):
        self.thread_file.write_text("me\n")
        updated = datetime.fromtimestamp(time.time() - quiet, timezone.utc).isoformat().replace("+00:00", "Z")
        self.threads({"threadId": "me", "projectId": "p-me", "createdBy": "user", "status": status,
                      "providerInstanceId": INSTANCES[login], "updatedAt": updated},
                     *({"providerInstanceId": "claude_team", **worker} for worker in workers))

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
        self.assertEqual(call[2:], ["--title", "Orchestrator", "--provider", "claude_team", "--model", "claude-opus-5-6",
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
        others = [{**thread, "threadId": "x", "createdBy": by, "creationSource": source}
                  for by, source in (("system", "server"), ("user", "web"))]
        ours = {**thread, "threadId": "script", "createdBy": "user", "creationSource": "server"}  # From t3-worker.
        self.stub("hc", f"echo '{json.dumps([{**thread, 'createdBy': 'agent'}, ours, *others])}'")
        self.me()
        calls = self.watch()
        self.assertEqual(len(calls), 2)
        self.assertIn("(far)", calls[0][-1])
        self.assertIn("(script)", calls[1][-1])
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
        self.me(login="ultra")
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
        self.assertTrue(again[1].startswith("EMERGENCY: "))  # The timers stand still, so it must pass the inbox.

    def test_a_refused_message_stops_nothing_and_repeats_nothing(self):
        """While `routines` waits for a background task, T3 Code refuses a message with --fresh."""
        old = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat().replace("+00:00", "Z")
        routines = {"threadId": "r", "title": "routines", "projectId": "p-shop", "createdBy": "user", "waitingForInput": True}
        workers = [{"threadId": "w1", "status": "failed"},
                   {"threadId": "w2", "projectId": "p-shop", "status": "completed", "latestRunId": "r2", "updatedAt": old}]
        self.state.write_text(json.dumps({"silent": {}}))
        self.write(self.folder / "timers.md", "")
        self.message("other", sender="other")
        self.usage(FULL, ROOM)
        stub = self.stubs / "t3"
        works = stub.read_text()
        stub.write_text(works.replace('if fails.exists()', 'if "--fresh" in args and args[2] == "r":\n    sys.exit("still running")\nif fails.exists()', 1))
        self.me(routines, *workers)
        self.t3_calls()
        output, calls = self.run_it("--watch")
        self.assertIn("this message waits for the next run", output)
        calls = [call for call in calls if call[0] == "me"]
        self.assertIn("The worker routines (r) waits for an answer", calls[0][1])
        self.assertIn("Automatic message from t3-orchestrator", calls[1][1])  # The step after the reports still runs.
        self.assertEqual([call for call in self.watch() if call[0] == "me"], [])

        stub.write_text(works)
        failed, silent = self.watch()
        self.assertIn("The worker w1", failed[2])
        self.assertIn("ended a turn without a report: w2", silent[2])
        self.assertEqual(self.watch(), [])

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
        self.check_move(self.watch(), "claudeAgent", handoff=True)

    def test_a_report_does_not_go_to_a_session_that_moves(self):
        self.me({"threadId": "w1", "status": "failed"}, status="failed")
        self.usage(NEARLY, ROOM)
        self.check_move(self.watch(), "claudeAgent", handoff=False)
        self.me({"threadId": "w1", "status": "failed"}, login="ultra", status="running")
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
        self.assertNotIn("Admins", question[1])
        self.assertEqual(self.watch(), [])  # The old file does not count.
        self.handoff.write_text("new\n")
        self.me(status="running")
        self.assertEqual(self.watch(), [])
        self.me()
        self.check_move(self.watch(), "claudeAgent", handoff=True)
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
        self.check_move(self.watch(), "claudeAgent", handoff=False)

    def test_stopped_session_moves_at_once(self):
        self.usage(NEARLY, ROOM)
        self.handoff.write_text("old\n")
        self.me(status="failed")
        self.check_move(self.watch(), "claudeAgent", handoff=False)

    def test_session_that_stops_after_its_handoff_keeps_it(self):
        self.usage(FULL, ROOM)
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.handoff.write_text("new\n")
        self.me(status="failed")
        self.check_move(self.watch(), "claudeAgent", handoff=True)

    def test_goes_back_only_when_quiet(self):
        self.me(login="ultra", quiet=60)
        self.assertEqual(self.watch(), [])
        self.me(login="ultra")
        (question,) = self.watch()
        self.assertIn("You move to the login team", question[1])
        self.assertIn("Admins of the Team organization", question[1])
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

    def test_a_limit_takes_no_message_away(self):
        """The reset is near, and Phillip waits for an answer. The move comes at once, and the messages go along."""
        instance = INSTANCES["team"]
        self.usage(reading(17, 100, time.time() + 600), FULL)
        self.codex(20)
        self.run_of("me", 1, "failed", instance, "Report of fix.", reset=10)
        self.run_of("me", 2, "failed", instance, "What is open?", reset=10, minutes=2, createdBy="user", creationSource="web")
        self.run_of("me", 3, "queued", instance, "Report of shop.", minutes=1)
        self.me(status="failed")
        configure, send = self.watch()
        self.assertEqual(configure[2], "codex")
        for part in ("Report of fix.", "From Phillip", "What is open?", "Report of shop."):
            self.assertIn(part, send[2])
        self.assertEqual(self.rpc_calls(), [("queued-run.cancel", "me-3")])

    def test_what_phillip_typed_on_ultra_does_not_go_to_team(self):
        self.usage(ROOM, FULL)
        self.run_of("me", 1, "failed", "claudeAgent", "A private question", reset=60, createdBy="user", creationSource="web")
        self.run_of("me", 2, "failed", "claudeAgent", "Report of fix.", reset=60)
        self.me(login="ultra", status="failed")
        text = self.watch()[1][2]
        self.assertIn("Report of fix.", text)
        self.assertNotIn("A private question", text)
        self.assertIn("Phillip wrote 1 messages that got no answer", text)

    def test_after_the_reset_it_continues(self):
        for ago, calls in ((5, 0), (15, 1)):
            self.run_of("me", ago, "failed", "claude_team", f"Report {ago}.", reset=-ago, minutes=30)
            self.me(status="failed")
            sent = self.watch()
            self.assertEqual(len(sent), calls)
            if not calls:
                with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
                    db.execute("delete from orchestration_v2_projection_runs")
        self.assertIn("Report 15.", sent[0][1])

    def test_a_limit_is_no_broken_check(self):
        """29 Dec 2026: the full login of `routines` settled its thread and woke the orchestrator, again and again."""
        routines = {"threadId": "r", "title": "routines", "createdBy": "user", "status": "failed"}
        for thread in ("r", "w1", "w2"):
            self.run_of(thread, 1, "failed", "claude_team", reset=20)
        self.run_of("w2", 2, "completed", "claude_team", "", minutes=5)  # A notice without work.
        self.me(routines, {"threadId": "w1", "status": "failed"}, {"threadId": "w2", "status": "completed"})
        self.state.write_text(json.dumps({"silent": {}}))
        self.t3_calls()
        self.run_script(T3 / "bin/t3-orchestrator", "--watch")
        self.assertEqual(self.t3_calls("settle", "send"), [])

    def test_a_stop_that_nobody_moves_is_reported(self):
        for thread in ("w1", "w2"):
            self.run_of(thread, 1, "failed", "claude_team", reset=200, minutes=40)
        self.write(self.folder / "t3-takeover.json", '{"waits": {"w2": "w2-1"}}')  # It waits for a reset, as it must.
        self.me({"threadId": "w1", "status": "failed"}, {"threadId": "w2", "status": "failed"})
        (call,) = self.watch()
        self.assertIn("The worker w1 (w1) was stopped by a full login more than 30 minutes ago", call[1])
        self.assertEqual(self.watch(), [])

    def test_a_routines_that_nobody_moves_is_replaced(self):
        """30 Dec 2026, 23:21Z to 00:46Z: each timer was one more stop, so the last stop was never 30 minutes old."""
        for number, minutes in enumerate((40, 20, 5)):
            self.run_of("r", number, "failed", "claude_team", reset=200, minutes=minutes)
        self.me({"threadId": "r", "title": "routines", "createdBy": "user", "status": "failed"})
        self.t3_calls()
        self.run_script(T3 / "bin/t3-orchestrator", "--watch")
        settle, call = self.t3_calls("settle", "send")
        self.assertEqual((settle, call[0]), (["r"], "me"))
        self.assertIn("t3-takeover did not move it", call[1])
        self.assertIn("t3-timers starts a new one", call[1])
        self.assertEqual(json.loads((self.folder / "t3-takeover.json").read_text())["left"], ["r-0", "r-1", "r-2"])

    def test_no_paid_credits(self):
        """At a full ChatGPT plan, the move does not wait for a handoff or for the end of the turn."""
        self.usage(FULL, FULL)
        self.codex(97)
        self.run_of("me", 1, "running", "codex", "Report of fix.")
        self.thread_file.write_text("me\n")
        self.me(login="chatgpt", status="idle")
        configure, send = self.watch()
        self.assertEqual(configure[2], "claude_team")

    def test_forced_move(self):
        self.me(status="running")
        self.assertEqual(self.run_it("--to", "ultra")[1], [])
        self.me()
        self.assertEqual(len(self.watch()), 1)
        self.handoff.write_text("new\n")
        self.check_move(self.watch(), "claudeAgent", handoff=True)
        self.me(login="ultra", quiet=0)
        self.assertEqual(self.watch(), [])

    def test_forced_move_to_the_same_login(self):
        self.me()
        self.assertEqual(self.run_it("--to", "team")[1], [])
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
        self.assertIn("on team, failed: move to ultra", output)
        self.assertEqual(files(), before)
