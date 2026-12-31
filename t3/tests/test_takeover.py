"""t3-takeover: which worker moves, where it goes, what goes along, and what never moves."""

import json
import shutil
import time
from datetime import datetime, timezone

from scratch import HERDR, T3, ScratchHome

INSTANCES = {"ultra": "claudeAgent", "team": "claude_team", "chatgpt": "codex"}
FULL, ROOM = 99, 10
HEAD = "| name | when | repeat | to | prompt |\n|---|---|---|---|---|\n"


class Takeover(ScratchHome):
    def setUp(self):
        super().setUp()
        self.folder = self.home / ".herdr/orchestrator"
        self.write(self.folder / "t3-thread", "me\n")
        self.write(self.folder / "timers.md", HEAD + "| a | 1 1 * * * | yes | alert-watch | Do a. |\n")
        self.projects(("p", self.folder, None))
        self.write(self.home / ".t3/userdata/environment-id", "desk\n")
        self.log, self.number = self.home / "calls", 0
        shutil.copytree(HERDR / "lib", self.home / "herdr/lib", ignore=shutil.ignore_patterns("__pycache__"))
        self.write(self.home / "herdr/bin/herdr-claude-usage", "#!/bin/sh\nexit 9\n", 0o755)
        (self.stubs / "herdr-claude-usage").symlink_to(self.home / "herdr/bin/herdr-claude-usage")
        for name in ("claude", "hc"):  # No fresh reading, and no laptop.
            self.stub(name, "exit 1")
        self.stub_rpc()
        self.usage(FULL, FULL, ROOM)
        self.state(carried=[])

    def state(self, **values):
        self.write(self.folder / "t3-takeover.json", json.dumps(values))

    def usage(self, ultra, team, chatgpt, window=0, reset=None):
        """Set the week of each login, and the 5-hour window of team, with its reset in so many minutes."""
        for name, week, session in (("ultra", ultra, 0), ("team", team, window)):
            usage = {"used_percentage": week, "session_percentage": session, "resets_at": None,
                     "session_resets_at": time.time() + reset * 60 if reset and name == "team" else None}
            self.write(self.home / f".cache/herdr/claude-usage-{name}.json", json.dumps({"at": time.time(), "usage": usage}))
        answer = {"id": 1, "result": {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {"usedPercent": chatgpt}}}}
        self.stub("codex", f"echo '{json.dumps(answer)}'; cat >/dev/null")

    def workers(self, *workers, quiet=900):
        """A worker is (title, login, fields). Without a status, it stopped at the limit of its login, 120 minutes before the reset."""
        updated = datetime.fromtimestamp(time.time() - quiet, timezone.utc).isoformat().replace("+00:00", "Z")
        base = {"projectId": "p", "createdBy": "agent", "status": "failed", "settled": False, "waitingForInput": False,
                "model": "claude-opus-5-6", "updatedAt": updated}
        threads = [{**base, "threadId": title, "title": title, **more, "providerInstanceId": INSTANCES[login]}
                   for title, login, more in workers]
        for title, login, more in workers:
            if "status" not in more:
                self.stop(title, login)
        self.write(self.home / "threads.json", json.dumps(threads))
        self.write(self.stubs / "t3", f"""#!/usr/bin/env python3
import json, pathlib, sys
home, args = pathlib.Path({str(self.home)!r}), sys.argv[1:]
threads = json.loads((home / "threads.json").read_text())
if args[1] == "list":
    print(json.dumps(threads))
elif args[1] == "show":
    found = next((thread for thread in threads if thread["threadId"] == args[2]), {{"status": "idle", "providerInstanceId": "claude_team"}})
    # An interrupt ends the turn.
    ended = (home / "rpc").exists() and "run.interrupt" in (home / "rpc").read_text()
    print(json.dumps({{"thread": {{**found, "status": "interrupted" if ended else found["status"]}}}}))
elif args[1] == "configure" and args[-1] == "--json":
    found = next(thread for thread in threads if thread["threadId"] == args[2])
    print(json.dumps({{"options": [{{"id": "effort", "value": found.get("effort", "medium")}}]}}))
elif args[0] == "auth":
    print("token")
else:
    ended = (home / "rpc").exists() and "thread.stop" in (home / "rpc").read_text()
    if args[1] == "configure" and (home / "t3-background").exists() and not ended:
        sys.exit("The current session is still running background agents or commands, and this change would end them.")
    interrupted = (home / "rpc").exists() and "run.interrupt" in (home / "rpc").read_text()
    if args[1] == "configure" and not interrupted and any(thread["threadId"] == args[2] and thread["status"] == "running" for thread in threads):
        sys.exit("The thread has an active turn.")
    fails = home / "t3-fails"
    if fails.exists() and args[1] in fails.read_text().split():
        sys.exit("T3 Code is not running")
    with (home / "calls").open("a") as calls:
        calls.write(json.dumps(args) + "\\n")
""", 0o755)

    def stop(self, title, login, text=None, reset=120, **more):
        self.number += 1
        return self.run_of(title, self.number, "failed", INSTANCES[login], text, reset=reset, **more)

    def run_it(self, *args, exit_code=0):
        self.log.unlink(missing_ok=True)
        self.output = self.run_script(T3 / "bin/t3-takeover", *args, exit_code=exit_code).stdout
        return [json.loads(line)[1:] for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def targets(self, calls):
        return {call[1]: call[3] for call in calls if call[0] == "configure"}

    def texts(self, calls):
        return [call[-1] for call in calls if call[0] == "send"]

    def digest(self):
        path = self.folder / "digest.md"
        return path.read_text() if path.exists() else ""

    def test_a_stop_moves_also_when_the_reset_is_near(self):
        """29 Dec 2026, 04:20Z to 04:50Z: nine workers stopped, and none moved, because the reset was less than 30 minutes away."""
        for minutes in (120, 29, 5):
            with self.subTest(minutes=minutes):
                self.usage(94, 17, 0, window=100, reset=minutes)
                self.stop("trips-ready", "team", reset=minutes)
                self.workers(("trips-ready", "team", {"status": "failed"}))
                self.assertEqual(self.targets(self.run_it("--auto")), {"trips-ready": "codex"})

    def test_a_stop_is_surer_than_a_reading(self):
        """The reading can be some minutes old, and a limit of one model is not in it."""
        self.usage(94, 17, 0, window=70, reset=60)
        self.workers(("fix", "team", {}))
        self.assertEqual(self.targets(self.run_it("--auto")), {"fix": "codex"})

    def test_codex_effort_keeps_the_claude_tier_rules(self):
        self.workers(("build", "team", {"effort": "high"}),
                     ("check", "team", {"model": "claude-sonnet-5-6", "effort": "high"}))
        choices = {call[1]: (call[5], call[7]) for call in self.run_it("--auto") if call[0] == "configure"}
        self.assertEqual(choices, {"build": ("gpt-6.3-astra", "reasoningEffort=medium"),
                                   "check": ("gpt-6.2-sol", "reasoningEffort=high")})

    def test_order_of_the_logins(self):
        for room, source, target in (
            ((FULL, ROOM, ROOM), "ultra", "claude_team"), ((ROOM, FULL, ROOM), "team", "claudeAgent"),
            ((89, FULL, ROOM), "team", "claudeAgent"), ((90, FULL, ROOM), "team", "codex"),  # The reserve of ultra.
            ((FULL, 94, ROOM), "ultra", "claude_team"), ((FULL, 95, ROOM), "ultra", "codex"),
            ((FULL, FULL, FULL), "team", None),
        ):
            with self.subTest(room=room, source=source):
                self.usage(*room)
                self.workers((f"fix{self.number}", source, {}))
                self.assertEqual(list(self.targets(self.run_it("--auto")).values()), [target] if target else [])

    def test_what_never_moves(self):
        self.workers(("me", "team", {}), ("hand", "team", {"createdBy": "user"}), ("done", "team", {"status": "completed"}),
                     ("busy", "team", {"status": "running"}), ("background", "team", {"status": "waiting"}),
                     ("asks", "team", {"waitingForInput": True}), ("broken", "team", {"status": "failed"}))
        self.assertEqual(self.targets(self.run_it("--auto")), {})

    def test_routines_moves_first(self):
        self.workers(("fix", "team", {}), ("routines", "team", {"createdBy": "user"}))
        self.assertEqual(list(self.targets(self.run_it("--auto"))), ["routines", "fix"])

    def test_a_stop_behind_a_run_without_work(self):
        """T3 Code ends a notice of a background command as "completed", also at a full login. The worker still stands still."""
        self.stop("stale-points", "team")
        self.run_of("stale-points", 90, "completed", "claude_team", "", minutes=5)
        self.workers(("stale-points", "team", {"status": "completed"}))
        self.assertEqual(self.targets(self.run_it("--auto")), {"stale-points": "codex"})
        self.run_of("stale-points", 91, "completed", "codex", minutes=1)
        self.assertEqual(self.targets(self.run_it("--auto")), {})

    def test_open_messages_go_along(self):
        self.run_of("fix", 50, "completed", "claude_team", "answered before", minutes=60)
        self.stop("fix", "team", "Ship #1 now.")
        self.stop("fix", "team", "Also ship #2.", minutes=5)
        self.run_of("fix", 60, "queued", "claude_team", "And #3.", minutes=1)
        self.workers(("fix", "team", {"status": "failed"}))
        (text,) = self.texts(self.run_it("--auto"))
        self.assertLess(text.index("Ship #1 now."), text.index("Also ship #2."))
        self.assertIn("And #3.", text)
        self.assertNotIn("answered before", text)
        self.assertEqual(self.rpc_calls(), [("queued-run.cancel", "fix-60")])

        # The next login stops too. The text of the first move is not in the second one, but the messages still are.
        self.stop("fix", "chatgpt", text, minutes=0)
        self.usage(ROOM, FULL, FULL)
        self.workers(("fix", "chatgpt", {"status": "failed", "model": "gpt-6.3-astra"}))
        (again,) = self.texts(self.run_it("--auto"))
        self.assertEqual([again.count(part) for part in ("Ship #1 now.", "And #3.", "You continue the work")], [1, 1, 1])

    def test_a_standing_worker_gets_each_message_again(self):
        self.stop("routines", "team", "[Timer hour-log] Do it.", session="s1")
        self.stop("routines", "team", "From fix: set a timer.", session="s2")
        self.run_of("routines", 80, "completed", "claude_team", "another session", minutes=1, session="s3")
        self.workers(("routines", "team", {"status": "completed"}))
        calls = self.run_it("--auto")
        self.assertEqual(self.targets(calls), {"routines": "codex"})
        first, second = self.texts(calls)
        self.assertTrue(first.startswith("[Timer hour-log] Do it.") and second.startswith("From fix: set a timer."))
        self.assertIn("You are the worker `routines` in a fresh session", second)
        self.assertTrue(all("--fresh" in call for call in calls if call[0] == "send"))
        self.workers(("routines", "chatgpt", {"status": "completed"}))
        self.assertEqual(self.run_it("--auto"), [])

    def test_a_standing_worker_leaves_before_the_stop(self):
        self.usage(FULL, 17, ROOM, window=90, reset=20)
        idle = {"status": "completed"}
        self.workers(("alert-watch", "team", idle), ("fix", "team", idle), quiet=10)
        calls = self.run_it("--auto")
        self.assertEqual(self.targets(calls), {"alert-watch": "codex"})
        self.assertIn("Do nothing now", self.texts(calls)[0])
        self.usage(FULL, 17, ROOM, window=89, reset=20)
        self.assertEqual(self.run_it("--auto"), [])

    def test_a_broken_table_does_not_stop_a_move(self):
        self.write(self.folder / "timers.md", "nothing\n")
        self.workers(("routines", "team", {}))
        self.assertEqual(self.targets(self.run_it("--auto")), {"routines": "codex"})

    def test_a_worker_that_needs_ultra_waits(self):
        self.write(self.folder / "t3-pins.json", '{"hour-log": "ultra"}')
        self.usage(FULL, ROOM, ROOM)
        self.workers(("hour-log", "ultra", {}))
        self.assertEqual(self.run_it("--auto"), [])
        self.assertEqual(self.run_it("--auto"), [])
        self.assertEqual(self.digest().count("hour-log: waits, because it needs ultra, and ultra is full until"), 1)
        self.assertEqual(list(json.loads((self.folder / "t3-takeover.json").read_text())["waits"]), ["hour-log"])
        # Its reset passed. T3 Code gets 10 minutes, then the script continues it, also in the reserve of ultra.
        self.usage(94, ROOM, ROOM)
        for ago, moves in ((-5, 0), (-15, 1)):
            self.stop("log", "ultra", "Do the hours.", reset=ago, minutes=30)
            self.workers(("log", "ultra", {"status": "failed"}))
            self.write(self.folder / "t3-pins.json", '{"log": "ultra"}')
            calls = self.run_it("--auto")
            self.assertEqual((self.targets(calls), len(self.texts(calls))), ({}, moves))
        self.assertNotIn("--fresh", calls[0])
        self.assertIn("Do the hours.", calls[0][-1])

    def test_to_chatgpt_and_back(self):
        self.workers(("fix", "team", {"model": "claude-sonnet-5-6"}))
        configure, send = self.run_it("--auto")
        self.assertEqual(configure[2:], ["--provider", "codex", "--model", "gpt-6.2-sol", "--option", "reasoningEffort=medium"])
        self.assertEqual(send[1:3], ["fix", "--fresh"])
        self.assertIn("fix: moved from team to chatgpt", self.digest())  # No message for a move.
        self.run_of("fix", 70, "completed", "codex", minutes=6)
        self.usage(FULL, ROOM, ROOM)
        self.write(self.folder / "t3-pins.json", '{"codex-on-purpose": "chatgpt"}')
        idle = {"status": "completed", "model": "gpt-6.2-sol"}
        self.workers(("fix", "chatgpt", idle), ("codex-on-purpose", "chatgpt", idle), ("new", "chatgpt", idle))
        asks = self.run_it("--auto")
        self.assertEqual([call[:2] for call in asks], [["send", "fix"], ["send", "new"]])
        self.assertIn("Bring .context/handoff.md in your folder up to date", asks[0][-1])
        self.assertIn("admins of the Team organization".lower(), asks[0][-1].lower())
        self.workers(("fix", "chatgpt", {**idle, "status": "running"}), ("new", "chatgpt", idle), quiet=-5)
        configure, send = self.run_it("--auto")  # `new` wrote its handoff, and `fix` still writes.
        self.assertEqual(configure[1:], ["new", "--provider", "claude_team", "--model", "claude-sonnet-5-6", "--option", "effort=medium"])
        self.workers(("fix", "chatgpt", idle), quiet=-5)
        self.assertEqual(self.targets(self.run_it("--auto")), {"fix": "claude_team"})

    def test_back_only_with_clear_room(self):
        for team, window, source, expected in (
            (84, 69, "ultra", 1), (85, 0, "ultra", 0), (17, 70, "ultra", 0), (17, 5, "ultra", 1), (17, 5, "team", 0)):
            with self.subTest(team=team, window=window, source=source):
                self.state(carried=[])
                self.usage(ROOM, team, ROOM, window=window, reset=60)
                self.workers(("fix", source, {"status": "completed"}))
                self.assertEqual(len(self.run_it("--auto")), expected)
        self.workers(("fix", "ultra", {"status": "completed"}), quiet=200)
        self.assertEqual(self.run_it("--auto"), [])

    def test_team_gets_no_old_conversation(self):
        self.usage(FULL, ROOM, ROOM)
        self.workers(("fix", "ultra", {}))
        text = self.run_it("--auto")[1][3]
        self.assertIn("Do not open old transcripts", text)
        self.assertNotIn("t3 thread show", text)

    def test_nobody_stays_on_a_full_chatgpt_plan(self):
        self.usage(FULL, FULL, FULL)
        self.run_of("fix", 1, "running", "codex", "Do it.")
        self.workers(("fix", "chatgpt", {"status": "running", "activeRunId": "fix-1", "model": "gpt-6.3-astra"}))
        calls = self.run_it("--auto")
        self.assertEqual(self.targets(calls), {"fix": "claude_team"})  # A full Claude login only stops. It takes no paid credits.
        self.assertIn("Do it.", self.texts(calls)[0])
        self.assertEqual(self.rpc_calls(), [("run.interrupt", "fix-1")])

    def test_one_message_when_all_are_full(self):
        self.usage(FULL, 17, FULL, window=100, reset=60)
        self.workers(("fix", "team", {}))
        (call,) = self.run_it("--auto")
        self.assertEqual(call[:2], ["send", "me"])
        self.assertIn("All three logins are full", call[2])
        self.assertIn("team has room again on", call[2])
        self.assertIn("logins [for Phillip]: All three", self.digest())
        self.assertEqual(self.run_it("--auto"), [])
        self.usage(FULL, ROOM, FULL)
        self.workers()
        self.assertEqual(self.run_it("--auto"), [])
        self.assertNotIn("told_full", json.loads((self.folder / "t3-takeover.json").read_text()))

    def test_a_broken_move_goes_on_and_does_not_stop_the_others(self):
        self.workers(("fix", "team", {}), ("other", "team", {}))
        self.write(self.home / "t3-fails", "send")
        self.assertEqual(list(self.targets(self.run_it("--auto", exit_code=1))), ["fix", "other"])
        (self.home / "t3-fails").unlink()
        self.workers(("fix", "chatgpt", {"status": "failed"}), ("other", "chatgpt", {"status": "failed"}))
        calls = self.run_it("--auto")
        self.assertEqual([call[:3] for call in calls if call[0] == "send"], [["send", "fix", "--fresh"], ["send", "other", "--fresh"]])
        self.assertIn("ran on the login team", calls[1][3])

    def test_the_first_run_leaves_old_stops_of_standing_workers(self):
        self.state()
        self.stop("routines", "team", "An old message.")
        self.workers(("routines", "team", {"status": "completed"}), ("fix", "team", {}))
        first, second = self.texts(self.run_it("--auto"))
        self.assertIn("Do nothing now", first)
        self.assertIn("You are the worker `fix`", second)

    def test_a_laptop_worker(self):
        far = {"threadId": "far", "title": "far", "status": "failed", "createdBy": "agent", "waitingForInput": False,
               "providerInstanceId": "claude_team", "updatedAt": "2026-01-01T00:00:00Z",
               "stop": {"runs": ["r"], "login": "team", "reset": time.time() + 600, "at": time.time() - 60}}
        self.stub("hc", f"""case "$*" in *logins.py*) echo '{json.dumps([far])}' ;; *) printf '%s\\n' "$*" >>{self.home}/hc-calls ;; esac""")
        self.workers()
        self.run_it("--auto")
        call = (self.home / "hc-calls").read_text()
        for part in ("t3-takeover far --to chatgpt", "--reason team is full", "--parent me --parent-environment desk", "--interrupt"):
            self.assertIn(part, call)
        self.assertIn("far: moved from team to chatgpt on the laptop", self.digest())

        # What the laptop does with that call. It has no orchestrator.
        (self.folder / "t3-thread").unlink()
        self.workers(("far", "team", {}))
        text = self.texts(self.run_it("far", "--to", "chatgpt", "--reason", "team is full", "--interrupt", "--parent", "me",
                                      "--parent-environment", "desk"))[0]
        self.assertIn("Parent thread: me. Report with t3_thread_send to that thread, and pass environmentId desk", text)

    def test_a_background_task_does_not_hold_a_stopped_worker(self):
        """30 Dec 2026, 22:36Z to 00:47Z: a background task of `routines` held the move, so 13 messages got no answer."""
        (self.home / "t3-background").touch()
        idle = {"status": "completed"}
        self.usage(ROOM, FULL, ROOM)
        self.workers(("routines", "team", idle))
        for _ in range(4):  # It leaves early. The task can still end by itself, so that is no failure.
            self.assertEqual(self.run_it("--auto"), [])
            self.assertIn("routines moves later: a background task still runs", self.output)
        self.stop("routines", "team", "[Timer a] Do it.", session="s1")
        self.stop("routines", "team", "[Timer b] Do it.", session="s2")
        self.workers(("routines", "team", {"status": "failed"}))
        calls = self.run_it("--auto")
        self.assertEqual(self.rpc_calls(), [("thread.stop", "routines")])
        self.assertEqual(self.targets(calls), {"routines": "claudeAgent"})
        self.assertEqual([text[:9] for text in self.texts(calls)], ["[Timer a]", "[Timer b]"])
        self.workers(("routines", "ultra", idle))
        self.assertEqual(self.run_it("--auto"), [])

    def test_a_worker_with_room_keeps_its_background_task(self):
        (self.home / "t3-background").touch()
        self.workers(("fix", "team", {"status": "completed"}))
        self.run_it("fix", "--to", "ultra", exit_code=1)
        self.assertEqual(self.rpc_calls(), [])
        self.assertEqual(self.targets(self.run_it("fix", "--to", "ultra", "--interrupt")), {"fix": "claudeAgent"})
        self.assertEqual(self.rpc_calls(), [("thread.stop", "fix")])

    def test_the_third_failure_reaches_the_orchestrator(self):
        self.workers(("fix", "team", {}), ("routines", "team", {}))
        self.write(self.home / "t3-fails", "configure")
        self.assertEqual([self.run_it("--auto", exit_code=1) for _ in range(2)], [[], []])
        calls = self.run_it("--auto", exit_code=1)
        told = {("routines" if "worker routines" in call[2] else "fix"): call for call in calls if call[0] == "send"}
        self.assertEqual({name: call[1] for name, call in told.items()}, {"routines": "me", "fix": "me"})
        self.assertIn("could not move the worker fix (fix) from team to chatgpt, 3 times in a row. The error: ", told["fix"][2])
        self.assertIn("T3 Code is not running", told["fix"][2])
        self.assertIn("t3-timers starts a new one now", told["routines"][2])
        self.assertIn("could not move the worker routines", self.digest())
        self.assertEqual([call for call in calls if call[0] == "settle"], [["settle", "routines"]])
        self.assertEqual(self.rpc_calls(), [("thread.stop", "routines")])

        # The new thread gets what the old one did not answer. The orchestrator hears nothing more.
        (self.home / "t3-fails").unlink()
        self.workers(("new", "chatgpt", {"status": "completed", "title": "routines"}))
        (call,) = self.run_it("--auto")
        self.assertEqual(call[:3], ["send", "new", "--fresh"])
        self.assertIn("text 2", call[3])
        self.assertEqual(self.run_it("--auto"), [])

    def test_a_second_broken_routines_is_not_replaced(self):
        self.state(carried=[], replaced=time.time() - 600)
        self.workers(("routines", "team", {}))
        self.write(self.home / "t3-fails", "configure")
        for _ in range(2):
            self.run_it("--auto", exit_code=1)
        (call,) = self.run_it("--auto", exit_code=1)
        self.assertEqual(call[:2], ["send", "me"])
        self.assertIn("the second time in an hour", call[2])
        self.assertTrue(call[2].startswith("EMERGENCY: "))
        self.assertEqual(self.run_it("--auto", exit_code=1), [])

    def test_a_failure_that_nobody_heard_is_told_again(self):
        self.workers(("routines", "team", {}))
        self.write(self.home / "t3-fails", "configure settle")
        for _ in range(3):
            self.assertEqual(self.run_it("--auto", exit_code=1), [])
        self.write(self.home / "t3-fails", "configure")
        self.assertEqual([call[0] for call in self.run_it("--auto", exit_code=1)], ["settle", "send"])

    def test_phillip_moved_it_by_hand(self):
        """31 Dec 2026, 00:47Z: `routines` was on ultra, but its old stops on team counted as a stop of ultra."""
        self.usage(ROOM, FULL, ROOM)
        self.stop("routines", "team", "[Timer a] Do it.", session="s1")
        self.stop("fix", "team", "Do this.")
        idle = {"status": "completed"}
        self.workers(("routines", "ultra", idle), ("fix", "ultra", idle))
        (call,) = self.run_it("--auto")  # `fix` keeps its conversation. Phillip's next message continues it.
        self.assertEqual(call[:3], ["send", "routines", "--fresh"])
        self.assertTrue(call[3].startswith("[Timer a] Do it."))
        self.assertEqual(self.run_it("--auto"), [])

    def test_by_hand_to_another_login_than_the_open_move(self):
        self.usage(ROOM, FULL, ROOM)
        self.state(carried=[], moving={"fix": {"source": "team", "target": "chatgpt", "reason": "team is full", "runs": ["fix-1"],
                                               "model": "gpt-6.3-astra", "effort": "medium"}})
        self.workers(("fix", "team", {}))
        calls = self.run_it("fix", "--to", "ultra")
        self.assertEqual(self.targets(calls), {"fix": "claudeAgent"})
        self.assertIn("text 1", self.texts(calls)[0])

    def test_a_full_chatgpt_plan_ends_a_move_that_waits(self):
        """A move back can wait for a background task. At a full plan it cannot, because each turn takes paid credits."""
        (self.home / "t3-background").touch()
        for state in ({"status": "completed"}, {"status": "running", "activeRunId": "fix-9"}):
            with self.subTest(state=state["status"]):
                self.state(carried=[], asked={"fix": time.time() - 900}, models={"fix": {"model": "claude-haiku-5-5", "effort": "low"}})
                self.usage(ROOM, FULL, ROOM)
                self.workers(("fix", "chatgpt", {"status": "completed", "model": "gpt-6.3-astra"}))
                self.assertEqual(self.run_it("--auto"), [])
                self.assertIn("fix moves later", self.output)
                self.usage(ROOM, FULL, FULL)
                self.workers(("fix", "chatgpt", {"model": "gpt-6.3-astra", **state}))
                calls = self.run_it("--auto")
                self.assertEqual({call[1]: (call[3], call[5]) for call in calls if call[0] == "configure"},
                                 {"fix": ("claudeAgent", "claude-haiku-5-5")})
                ended = [("run.interrupt", "fix-9")] if "activeRunId" in state else []
                self.assertEqual(self.rpc_calls(), [*ended, ("thread.stop", "fix")])

    def test_a_turn_that_just_started_ends_in_the_next_run(self):
        """A busy thread has no run to interrupt in its first moments. At a full ChatGPT plan, the next run must do it."""
        self.usage(ROOM, FULL, FULL)
        self.workers(("fix", "chatgpt", {"status": "running", "model": "gpt-6.3-astra"}))
        self.assertEqual(self.run_it("--auto"), [])
        self.assertIn("fix moves later: it is in a turn", self.output)
        self.workers(("fix", "chatgpt", {"status": "running", "activeRunId": "fix-9", "model": "gpt-6.3-astra"}))
        self.assertEqual(self.targets(self.run_it("--auto")), {"fix": "claudeAgent"})
        self.assertEqual(self.rpc_calls(), [("run.interrupt", "fix-9")])

    def test_a_question_to_phillip_does_not_lose_the_messages_of_an_open_move(self):
        self.usage(ROOM, FULL, FULL)
        self.run_of("fix", 1, "cancelled", "codex", "Do this too.")
        self.run_of("fix", 2, "running", "codex")
        self.state(carried=[], ended=["fix-1"], moving={"fix": {
            "source": "chatgpt", "target": "ultra", "reason": "the ChatGPT plan is full", "runs": ["fix-1"],
            "model": "claude-opus-5-6", "effort": "high"}})
        self.workers(("fix", "chatgpt", {"status": "running", "activeRunId": "fix-2", "waitingForInput": True}))
        self.assertEqual(self.run_it("--auto"), [])
        self.workers(("fix", "chatgpt", {"status": "completed"}))
        self.assertIn("Do this too.", self.texts(self.run_it("--auto"))[0])

    def test_a_laptop_worker_with_room_keeps_its_background_task(self):
        far = {"threadId": "far", "title": "far", "status": "completed", "createdBy": "agent", "waitingForInput": False,
               "providerInstanceId": "codex", "updatedAt": "2026-01-01T00:00:00Z"}
        self.usage(FULL, ROOM, ROOM)
        self.state(carried=[], asked={"far": time.time() - 900})
        self.workers()
        self.stub("hc", f"""case "$*" in *logins.py*) echo '{json.dumps([far])}' ;; *) printf '%s\n' "$*" >>{self.home}/hc-calls
            case "$*" in *"t3-takeover far"*) echo "t3-takeover: far moves later, because a background task still runs." >&2; exit 1 ;; esac ;; esac""")
        for _ in range(4):  # It is no failure, and nobody asks for a second handoff.
            self.assertEqual(self.run_it("--auto"), [])
        calls = (self.home / "hc-calls").read_text().splitlines()
        self.assertEqual([("t3-takeover far --to team" in call, "--interrupt" in call) for call in calls], [(True, False)] * 4)

        # Without room on the better login, the move is off. The next one starts with a question again.
        self.usage(FULL, FULL, ROOM)
        self.run_it("--auto")
        self.usage(FULL, ROOM, ROOM)
        (self.home / "hc-calls").unlink()
        self.run_it("--auto")
        self.assertIn("t3 thread send far Automatic message from t3-takeover", (self.home / "hc-calls").read_text())

    def test_interrupt_also_ends_the_turn_of_an_open_move(self):
        """The laptop call without --interrupt left an open move. The next call has it, because the ChatGPT plan is full."""
        (self.home / "t3-background").touch()
        self.usage(ROOM, FULL, ROOM)
        self.workers(("far", "chatgpt", {"status": "completed", "model": "gpt-6.3-astra"}))
        self.run_it("far", "--to", "ultra", "--reason", "ultra has room again", exit_code=1)
        self.workers(("far", "chatgpt", {"status": "running", "activeRunId": "far-9", "model": "gpt-6.3-astra"}))
        calls = self.run_it("far", "--to", "ultra", "--reason", "the ChatGPT plan is full", "--interrupt")
        self.assertEqual(self.rpc_calls(), [("run.interrupt", "far-9"), ("thread.stop", "far")])
        self.assertEqual(self.targets(calls), {"far": "claudeAgent"})
        self.assertIn("because the ChatGPT plan is full", self.texts(calls)[0])

    def test_interrupt_after_the_login_changed_starts_a_new_session(self):
        """The first message failed. The next one must not find the conversation of the other login."""
        self.usage(FULL, ROOM, ROOM)
        self.workers(("fix", "ultra", {"status": "completed"}))
        self.write(self.home / "t3-fails", "send")
        self.assertEqual(self.targets(self.run_it("fix", "--to", "team", exit_code=1)), {"fix": "claude_team"})
        (self.home / "t3-fails").unlink()
        self.workers(("fix", "team", {"status": "completed"}))
        (call,) = self.run_it("fix", "--to", "team", "--interrupt")
        self.assertEqual(call[:3], ["send", "fix", "--fresh"])

    def test_by_hand(self):
        self.usage(ROOM, ROOM, FULL)
        self.workers(("fix", "team", {}), ("busy", "team", {"status": "running"}))
        self.assertEqual(self.targets(self.run_it("fix", "--to", "ultra")), {"fix": "claudeAgent"})
        self.assertEqual(self.run_it("fix", "--to", "chatgpt", exit_code=1), [])
        self.assertEqual(self.run_it("busy", "--to", "ultra", exit_code=1), [])
        self.assertEqual(self.run_it("other", "--to", "ultra", exit_code=1), [])

    def test_dry_run(self):
        self.workers(("fix", "team", {}))
        before = (self.folder / "t3-takeover.json").read_text()
        self.assertEqual(self.run_it("--dry-run"), [])
        self.assertIn("would move fix to chatgpt", self.output)
        self.assertEqual((self.folder / "t3-takeover.json").read_text(), before)
