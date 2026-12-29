import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from scratch import T3

HEAD = "# Timers\n\n| name | when | repeat | to | prompt |\n|---|---|---|---|---|\n"


def load():
    # The script prefers the installed files. The test takes those of this checkout.
    for name in ("threads", "logins"):
        sys.modules[name] = module_of(name, T3 / f"lib/{name}.py")
    return module_of("t3_timers", T3 / "bin/t3-timers")


def module_of(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


class Timers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()
        cls.addClassCleanup(lambda: (os.environ.pop("TZ") if old is None else os.environ.update(TZ=old), time.tzset()))
        cls.timers = load()
        cls.now = datetime(2026, 12, 28, 20, 0)

    def convert(self, when):
        return self.timers.schedules(when, self.now)

    def test_conversion(self):
        def daily(*times, **more):
            return [{"type": "fixed_time", "timeOfDay": moment, **more} for moment in times]
        for when, expected in (
            ("2026-12-31 08:32", [{"type": "once", "runAt": "2026-12-31T08:32:00-05:00"}]),
            ("2027-07-01 08:32", [{"type": "once", "runAt": "2027-07-01T08:32:00-04:00"}]),
            ("23 10 * * *", daily("10:23")),
            ("47 8,20 * * *", daily("08:47", "20:47")),
            ("41 */3 * * *", daily(*(f"{hour:02}:41" for hour in range(0, 24, 3)))),
            ("17 9 * * 1", daily("09:17", weekdays=[1])),
            ("17 9 * * 1-5", daily("09:17", weekdays=[1, 2, 3, 4, 5])),
            ("17 9 * * 7", daily("09:17", weekdays=[0])),
            ("5 * * * *", [{"type": "interval", "everyMs": 3600000}]),
            ("*/20 * * * *", [{"type": "interval", "everyMs": 1200000}]),
            ("32 19 4-6 1 *", [{"type": "once", "runAt": f"2027-01-0{day}T19:32:00-05:00"} for day in (4, 5, 6)]),
        ):
            with self.subTest(when):
                self.assertEqual(self.convert(when), expected)

    def test_refuses_what_it_cannot_convert(self):
        for when in ("*/5 8 * * *", "0 25 * * *", "0 9 1 * 1", "0,20,40 * * * *", "soon", "0 9 L * *"):
            with self.subTest(when), self.assertRaises(ValueError):
                self.convert(when)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        threads = sys.modules["threads"]
        for owner, name, value in ((threads, "THREAD_FILE", self.folder / "t3-thread"), (threads, "DIGEST", self.folder / "digest.md"),
                                   (self.timers, "TIMERS", self.folder / "timers.md"), (self.timers, "STATE_FILE", self.folder / "t3-timers.json")):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        threads.THREAD_FILE.write_text("me\n")

    def digest(self, *lines):
        (self.folder / "digest.md").write_text("".join(f"- {line}\n" for line in lines))

    def plan(self, text, tasks):
        return self.timers.plan(text, tasks, self.now, {"routines": "r", "watch": "w"}, "me")

    def task(self, saved, **more):
        return {**saved, "enabled": True, "lastRunAt": None, **more}

    def test_plan(self):
        text = HEAD + "| a | 23 10 * * * | yes | orchestrator | Do a \\| b. |\n| b | 2026-12-31 08:32 | no | orchestrator | Do b. |\n" \
            "| late | 2026-12-28 19:00 | no | orchestrator | Do late. |\n"
        save, delete, overdue = self.plan(text, [])
        self.assertEqual([task["title"] for task in save], ["a", "b"])
        self.assertEqual(save[0]["prompt"], "[Timer a] Do a | b.")
        self.assertEqual((save[0]["threadId"], save[0]["threadMode"]), ("me", "continue"))
        self.assertEqual((delete, overdue), ([], ["late"]))

        tasks = [self.task(task) for task in save]
        tasks[1]["schedule"] = {"type": "once", "runAt": "2026-12-31T13:32:00.000Z"}  # The same moment.
        mine = {"id": "scheduled-task:mine", "title": "by hand"}
        gone = self.task({**save[0], "id": "herdr-timer:gone:1023"})
        ran = self.task({"id": "herdr-timer:late:202612281900", "title": "late"}, lastRunAt="2026-12-29T00:00:00Z")
        self.assertEqual(self.plan(text, [*tasks, mine, gone, ran]), ([], ["herdr-timer:gone:1023"], []))

        tasks[0]["enabled"] = False
        changed = self.plan(text.replace("Do b.", "Do c."), tasks)[0]
        self.assertEqual([task["title"] for task in changed], ["a", "b"])

    def test_owner_of_a_row(self):
        text = HEAD + "| a | 23 10 * * * | yes | routines | Do a. |\n| b | 24 10 * * * | yes | watch | Do b. |\n" \
            "| c | 25 10 * * * | yes | gone | Do c. |\n"
        save = self.plan(text, [])[0]
        self.assertEqual([(task["threadId"], task["threadMode"]) for task in save],
                         [("r", "fresh_session"), ("w", "fresh_session"), ("r", "fresh_session")])
        self.assertTrue(save[1]["prompt"].startswith("[Timer b] Do b.\n"))
        self.assertIn("You are the worker `watch`", save[1]["prompt"])
        self.assertIn("\nParent thread: me.", save[1]["prompt"])
        tasks = [self.task(task) for task in save]
        self.assertEqual(self.plan(text, tasks)[0], [])
        tasks[1]["threadId"] = "the thread before a replacement"
        self.assertEqual([task["title"] for task in self.plan(text, tasks)[0]], ["b"])

    def test_old_table_without_owners(self):
        with self.assertRaisesRegex(ValueError, "header line"):
            self.timers.rows("| name | when | repeat | prompt |\n|---|---|---|---|\n| a | 1 1 * * * | yes | x |\n")

    def test_without_result(self):
        def found(schedule, last, watched="2026-12-28T06:00:00"):
            task = {"id": "herdr-timer:a:1", "lastRunAt": last, "schedule": schedule}
            return bool(self.timers.without_result([task], {"herdr-timer:a:1": watched} if watched else {}, self.now))
        evening = {"type": "fixed_time", "timeOfDay": "18:00"}  # Now is 20:00, which is 01:00Z.
        ran = "2026-12-28T23:00:05Z"
        self.digest("2026-12-28T15:00:00Z a: from the run before", "2026-12-28T23:10:00Z ab: another timer")
        for name, expected, *case in (
            ("no line", True, evening, ran),
            ("T3 Code never ran it", True, evening, None),
            ("made after its time", False, evening, None, "2026-12-28T19:00:00"),
            ("a timer of the orchestrator", False, evening, ran, None),
            ("still in time", False, {"type": "fixed_time", "timeOfDay": "18:45"}, None),
            ("it ran late", False, evening, "2026-12-29T00:30:00Z"),
            ("one time", True, {"type": "once", "runAt": "2026-12-28T23:00:00.000Z"}, ran),
            ("one time, later", False, {"type": "once", "runAt": "2026-12-29T23:00:00.000Z"}, None),
            ("another weekday", False, {**evening, "weekdays": [2]}, None),
        ):
            with self.subTest(name):
                self.assertEqual(found(*case), expected)
        self.digest("2026-12-28T23:10:00Z a [for Phillip]: good")
        self.assertFalse(found(evening, ran))

    def test_update(self):
        """A broken check goes to `routines` once, then to the orchestrator once, and a one-time row goes away after its result."""
        (self.folder / "timers.md").write_text(
            HEAD + "| a | 0 18 * * * | yes | routines | Do a. |\n| b | 2026-12-28 18:00 | no | routines | Do b. |\n")
        ids = {"a": "herdr-timer:a:1800", "b": "herdr-timer:b:202612281800"}
        (self.folder / "t3-timers.json").write_text(json.dumps(
            {"watched": dict.fromkeys(ids.values(), "2026-12-28T06:00:00"), "reported": {}}))
        prompt = sys.modules["threads"].for_worker("routines", "[Timer a] Do a.")
        ran = {"lastRunAt": "2026-12-28T23:00:05Z", "createdAt": "2026-12-20T12:00:00Z", "enabled": True, "title": "a",
               "prompt": prompt, "threadId": "r", "threadMode": "fresh_session"}
        tasks = [{**ran, "id": ids["a"], "schedule": {"type": "fixed_time", "timeOfDay": "18:00"}},
                 {**ran, "id": ids["b"], "schedule": {"type": "once", "runAt": "2026-12-28T23:00:00.000Z"}}]
        self.digest("2026-12-28T23:10:00Z b: good")

        class Clock(datetime):
            @classmethod
            def now(cls, zone=None):
                return self.now
        calls, sent = [], []

        def call(*requests):
            calls.extend(requests)
            return [{"tasks": tasks}]
        with mock.patch.multiple(self.timers, call=call, t3=lambda *args: sent.append(args), datetime=Clock,
                                 standing=lambda check: {"routines": "r"}), mock.patch("builtins.print"):
            self.timers.update("me", True)
            self.assertEqual(sent, [])
            self.assertIn("| b |", (self.folder / "timers.md").read_text())
            with mock.patch.object(sys.modules["threads"], "t3", lambda *args: sent.append(args)):
                self.timers.update("me", False)
                self.timers.update("me", False)
                (first,), sent[:] = sent[:], []
                Clock.now = classmethod(lambda cls, zone=None: self.now + timedelta(minutes=90))
                self.timers.update("me", False)
                self.timers.update("me", False)
        ((*_, thread, text),) = sent
        self.assertEqual(thread, "me")
        self.assertIn("also after a second try: a (2026-12-28T18:00)", text)
        *_, thread, fresh, text = first
        self.assertEqual((thread, fresh), ("r", "--fresh"))
        self.assertIn("within 90 minutes: a (2026-12-28T18:00)", text)
        self.assertNotIn("| b |", (self.folder / "timers.md").read_text())
        self.assertIn(["scheduledTasks.delete", {"id": ids["b"]}], calls)

    def test_missed(self):
        def task(row, moment, last=None, created="2026-12-20T12:00:00Z", **schedule):
            return {"id": f"herdr-timer:{row}:{moment.replace(':', '')}", "title": f"{row} {moment}", "createdAt": created,
                    "lastRunAt": last, "schedule": {"type": "fixed_time", "timeOfDay": moment, **schedule}}
        for name, tasks, expected in (  # Now is Monday 20:00 in New York, which is 01:00Z.
            ("ran", [task("a", "18:41", "2026-12-28T23:41:02Z")], []),
            ("missed today", [task("a", "18:41", "2026-12-27T23:41:02Z")], ["a 18:41"]),
            ("late, but T3 Code can still run it", [task("a", "19:50", "2026-12-28T00:50:00Z")], []),
            ("too old", [task("a", "07:00", "2026-12-27T12:00:00Z")], []),
            ("made after its time", [task("a", "18:41", created="2026-12-29T00:30:00Z")], []),
            ("another weekday", [task("a", "18:41", weekdays=[2])], []),
            ("the newest of one row", [task("a", "12:41"), task("a", "15:41"), task("b", "15:00")], ["a 15:41", "b 15:00"]),
            ("a later run did the work", [task("a", "15:41"), task("a", "18:41", "2026-12-28T23:41:02Z")], []),
        ):
            with self.subTest(name):
                self.assertEqual([found["title"] for found in self.timers.missed(tasks, self.now)], expected)

    def test_a_new_routines_starts_on_the_login_with_room(self):
        for login, provider in (("team", "claude_team"), ("ultra", "claudeAgent"), ("chatgpt", "codex"), (None, "claude_team")):
            started = []
            room = mock.Mock(**{"next.return_value": login})
            with self.subTest(login), mock.patch.multiple(self.timers, active=lambda: [], Room=lambda: room,
                                                          t3=lambda *args: started.append(args) or "thread new"), \
                    mock.patch("builtins.print"):
                self.assertEqual(self.timers.standing(False), {"routines": "new"})
                self.assertIn(provider, started[0])

    def test_two_rows_with_one_name(self):
        with self.assertRaises(ValueError):
            self.timers.rows(HEAD + "| a | 1 1 * * * | yes | routines | x |\n" * 2)
