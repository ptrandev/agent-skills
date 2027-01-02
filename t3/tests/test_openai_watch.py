"""t3-openai-watch: one alarm for each jump, silence on a normal day, and an alarm when it cannot read."""

import importlib.machinery
import importlib.util
import json
import sys
import time
import unittest
from datetime import datetime
from unittest.mock import patch

from scratch import T3, ScratchHome

HOUR = 3600
NOW = 1_800_000_000 // 86400 * 86400 + 12 * HOUR  # Noon of a day.


def load():
    sys.path.insert(0, str(T3 / "lib"))
    importlib.import_module("threads")  # The script prefers the installed one.
    loader = importlib.machinery.SourceFileLoader("openai_watch", str(T3 / "bin/t3-openai-watch"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("openai_watch", loader))
    loader.exec_module(module)
    return module


sys.dont_write_bytecode = True  # test_install compares each file in bin.
watch = load()


class Jumps(unittest.TestCase):
    def setUp(self):
        self.first = NOW - 30 * HOUR
        self.questions = {self.first + hour * HOUR: (40, 2.0) for hour in range(-168, 31)}
        self.hours = {self.first + hour * HOUR: {"Prod": {"gpt-6.2-sol": [2.5, 100]}} for hour in range(31)}
        self.state = {}

    def spend(self, key, hour, usd):
        self.hours[self.first + hour * HOUR].setdefault(key, {})["gpt-6-sol"] = [usd, 10]

    def look(self, now=NOW, bill=None):
        return watch.look(self.hours, bill or {}, self.questions, "Prod", self.state, now)

    def test_a_normal_day_is_silent(self):
        self.spend("Dev", 5, 9)
        self.spend("Dev", 20, 9)
        self.assertEqual(self.look(), [])

    def test_a_jump_of_a_developer_key_alarms_once(self):
        self.spend("Dev", 5, 16)
        self.spend("Dev", 6, 70)
        alarms = self.look()
        self.assertEqual(len(alarms), 1)
        self.assertIn("the key Dev used 16 USD", alarms[0])
        self.assertEqual(self.look(), [])

    def test_a_second_jump_after_quiet_hours_is_new(self):
        self.spend("Dev", 5, 16)
        self.spend("Dev", 15, 20)
        self.assertEqual(len(self.look()), 2)

    def test_a_slow_leak_alarms_on_the_day_limit(self):
        for hour in range(5, 29):
            self.spend("Dev", hour, 2)
        self.assertEqual(len(self.look()), 1)

    def test_a_developer_key_alarms_at_a_fast_hour_the_day_budget_and_each_doubling(self):
        day = NOW // 86400 * 86400

        def alarms(hour, usd):
            self.hours[day + hour * HOUR].setdefault("Mine", {})["gpt-6-sol"] = [usd, 10]
            return watch.look(self.hours, {}, self.questions, "Prod", self.state, NOW, {"Mine"})

        self.assertEqual(alarms(0, 4.9), [])
        self.assertEqual(alarms(1, 4.9), [])
        self.hours[day]["Mine"]["gpt-6-sol"][0] = self.hours[day + HOUR]["Mine"]["gpt-6-sol"][0] = 1
        self.assertIn("used 5 USD in one hour", alarms(2, 5.1)[0])
        self.assertIn("budget of 10 USD", alarms(3, 3.2)[0])
        self.assertEqual(alarms(4, 5), [])
        self.assertIn("used 20 USD", alarms(5, 5)[0])
        self.assertIn("used 170 USD", alarms(6, 150)[0])
        self.assertEqual(alarms(7, 1), [])

    def test_the_developer_budget_starts_again_at_midnight_utc(self):
        day = NOW // 86400 * 86400
        for hour in range(-4, 4):
            self.hours[day + hour * HOUR]["Mine"] = {"gpt-6-sol": [2.4, 10]}
        self.assertEqual(watch.look(self.hours, {}, self.questions, "Prod", self.state, NOW, {"Mine"}), [])

    def test_production_counts_against_its_questions(self):
        busy = self.first + 10 * HOUR
        self.questions[busy] = (400, 20.0)
        self.hours[busy]["Prod"]["gpt-6.2-sol"] = [21, 1000]
        self.assertEqual(self.look(), [])
        self.spend("Prod", 20, 14)
        alarms = self.look()
        self.assertEqual(len(alarms), 1)
        self.assertIn("more than its", alarms[0])

    def test_a_flood_of_questions_alarms(self):
        flood = self.first + 10 * HOUR
        self.questions[flood] = (1200, 60.0)
        self.hours[flood]["Prod"]["gpt-6.2-sol"] = [60, 3000]
        self.assertIn("flood of questions", self.look()[0])

    def test_a_late_report_alarms_once_and_a_late_hour_still_counts(self):
        for hour in range(20, 31):
            self.hours[self.first + hour * HOUR] = {}
        self.assertIn("is blind", self.look()[0])
        self.assertEqual(self.look(), [])
        self.spend("Dev", 22, 30)
        self.assertEqual(len(self.look()), 1)

    def test_a_bill_over_the_priced_usage_alarms_once(self):
        self.hours = {NOW - NOW % 86400 - 86400 + hour * HOUR: {"Prod": {"gpt-6.2-sol": [2.5, 100]}} for hour in range(37)}
        self.assertEqual(self.look(bill={"Prod": 65}), [])
        self.assertIn("20 USD more for the key Prod", self.look(bill={"Prod": 80})[0])
        self.assertEqual(self.look(bill={"Prod": 80}), [])

    def test_price(self):
        row = {"model": "gpt-6.2-sol-2026", "input_tokens": 3_000_000, "input_cached_tokens": 1_000_000,
               "input_cache_write_tokens": 1_000_000, "output_tokens": 1_000_000}
        self.assertAlmostEqual(watch.price(row), 14.6)
        self.assertAlmostEqual(watch.price({**row, "model": "gpt-6-sol"}), 14.7)
        self.assertAlmostEqual(watch.price({**row, "model": "gpt-6-luna"}), 0.735)


class Summary(unittest.TestCase):
    def test_bill_counts_the_project_across_keys_and_resets_on_the_first(self):
        first = int(datetime.fromisoformat("2027-01-01T00:00:00+00:00").timestamp())

        def costs(path, **params):
            self.assertEqual(path, "costs")
            self.assertEqual(params["group_by"], ["project_id"])
            return [{"start_time": first - offset * watch.DAY, "results": [
                {"project_id": project, "amount": {"value": amount}}
                for project, amount in [("prod", 90), ("dev", 1), ("dev", offset)]]}
            for offset in (1, 0)]

        line = watch.developer_summary(costs, "dev", first)
        self.assertIn("2.00 USD yesterday, 1.00 of 200 USD", line)

    @patch.object(watch.subprocess, "run")
    @patch.object(watch, "noted")
    def test_one_morning_note_across_both_eastern_offsets(self, noted, run):
        for stamp in ("2027-01-02T12:07:00+00:00", "2027-07-02T11:07:00+00:00"):
            now = int(datetime.fromisoformat(stamp).timestamp())
            noted.side_effect = [False, True]
            projects = [{"name": "Tests", "id": "dev"}]
            def costs(*args, **kwargs):
                return [{"start_time": kwargs["start_time"] + day * watch.DAY, "results": []} for day in (0, 1)]
            for offset in (-1, 0, 1, 2, 9):
                watch.morning_note(costs, projects, "Tests", now + offset * HOUR)
            run.assert_called_once()
            self.assertIn("0.00 USD yesterday", run.call_args.args[0][2])
            self.assertEqual(run.call_args.args[0][-1], "--for-phillip")
            run.reset_mock()

    @patch.object(watch.subprocess, "run")
    @patch.object(watch, "noted", return_value=False)
    def test_missing_data_retries_and_never_claims_zero(self, noted, run):
        now = int(datetime.fromisoformat("2027-01-02T12:07:00+00:00").timestamp())
        for offset in (0, 1):
            watch.morning_note(lambda *args, **kwargs: [], [{"name": "Tests", "id": "dev"}], "Tests", now + offset * HOUR)
        run.assert_called_once()
        self.assertIn("unavailable", run.call_args.args[0][2])


class Run(ScratchHome):
    def setUp(self):
        super().setUp()
        self.memory = self.write(self.home / ".herdr/orchestrator/openai-watch.json", "{}")
        self.projects(("p-shop", self.home / "Git/shop", None))
        self.stub_t3()
        self.threads({"threadId": "r", "title": "routines"})
        self.write(self.home / ".herdr/orchestrator/t3-thread", "me\n")

    def run_watch(self, *args, **options):
        return self.run_script(T3 / "bin/t3-openai-watch", *args, **options)

    def test_a_failed_read_alarms_after_six_hours_and_once(self):
        self.memory.write_text(json.dumps({"read": int(time.time()) - 5 * HOUR}))
        self.run_watch()
        self.assertEqual(self.t3_calls("send"), [])
        self.memory.write_text(json.dumps({"read": int(time.time()) - 7 * HOUR}))
        self.run_watch()
        self.run_watch()
        (call,) = self.t3_calls("send")
        self.assertEqual(call[:2], ["r", "--fresh"])
        self.assertIn("cannot read since", call[2])

    def test_an_alarm_that_was_not_sent_comes_again(self):
        self.memory.write_text(json.dumps({"read": int(time.time()) - 7 * HOUR}))
        self.write(self.home / "t3-fails", "send")
        self.run_watch(exit_code=1)
        (self.home / "t3-fails").unlink()
        self.t3_calls()
        self.run_watch()
        self.assertIn("cannot read since", self.t3_calls("send")[0][2])

    def test_out_sends_nothing_and_keeps_the_state(self):
        old = json.dumps({"read": int(time.time()) - 7 * HOUR})
        self.memory.write_text(old)
        self.run_watch("--out", self.home / "out")
        self.assertIn("cannot read since", (self.home / "out").read_text())
        self.assertEqual(self.t3_calls("send"), [])
        self.assertEqual(self.memory.read_text(), old)


if __name__ == "__main__":
    unittest.main()
