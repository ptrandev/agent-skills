import importlib.machinery
import importlib.util
import os
import sys
import time
import unittest
from datetime import datetime

from scratch import T3

HEAD = "# Timers\n\n| name | when | repeat | prompt |\n|---|---|---|---|\n"


def load():
    # The script prefers the installed threads.py. The test takes the one of this checkout.
    sys.modules["threads"] = module_of("threads", T3 / "lib/threads.py")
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

    def task(self, saved, **more):
        return {**saved, "enabled": True, "lastRunAt": None, **more}

    def test_plan(self):
        text = HEAD + "| a | 23 10 * * * | yes | Do a \\| b. |\n| b | 2026-12-31 08:32 | no | Do b. |\n" \
            "| late | 2026-12-28 19:00 | no | Do late. |\n"
        save, delete, overdue = self.timers.plan(text, [], self.now)
        self.assertEqual([task["title"] for task in save], ["a", "b"])
        self.assertEqual(save[0]["prompt"], "[Timer a] Do a | b.")
        self.assertEqual((delete, overdue), ([], ["late"]))

        tasks = [self.task(task) for task in save]
        tasks[1]["schedule"] = {"type": "once", "runAt": "2026-12-31T13:32:00.000Z"}  # The same moment.
        mine = {"id": "scheduled-task:mine", "title": "by hand"}
        gone = self.task({**save[0], "id": "herdr-timer:gone:1023"})
        ran = self.task({"id": "herdr-timer:late:202612281900", "title": "late"}, lastRunAt="2026-12-29T00:00:00Z")
        self.assertEqual(self.timers.plan(text, [*tasks, mine, gone, ran], self.now),
                         ([], ["herdr-timer:gone:1023"], []))

        tasks[0]["enabled"] = False
        changed = self.timers.plan(text.replace("Do b.", "Do c."), tasks, self.now)[0]
        self.assertEqual([task["title"] for task in changed], ["a", "b"])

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

    def test_two_rows_with_one_name(self):
        with self.assertRaises(ValueError):
            self.timers.rows(HEAD + "| a | 1 1 * * * | yes | x |\n" * 2)
