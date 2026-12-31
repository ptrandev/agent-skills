"""watch.mjs: which message of a member reaches the decider on the phone, the reminders, and the alarms when a check stops."""

import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ADA, BEN = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
START = datetime(2027, 2, 10, 15, 0, tzinfo=timezone.utc)  # 10 AM in New York.


def text_of(moment):
    return moment.isoformat().replace("+00:00", "Z")


class Watch(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        settings = json.loads((SKILL / "dry-run/settings.json").read_text())
        (self.home / "demo-settings.json").write_text(json.dumps({**settings, "schedule": "41 0-23 * * *"}))
        self.now, self.count = START, 0
        self.rows = {"asked": [], "answers": [], "reactions": []}
        self.watch("run")  # The first run.

    def watch(self, *args, code=0):
        """Run one command. Return the messages to the phone. The calls of the alarm in advance go to self.guard."""
        out, rows = self.home / "out.jsonl", self.home / "rows.json"
        out.write_text("")
        rows.write_text(json.dumps(self.rows))
        run = subprocess.run(["node", SKILL / "scripts/watch.mjs", *args, "--home", str(self.home), "--name", "demo", "--rows", str(rows),
                              "--out", str(out), "--now", text_of(self.now)], capture_output=True, text=True, timeout=30,
                             env={**os.environ, "HOME": str(self.home), "TZ": "America/New_York"})
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.printed = run.stdout + run.stderr
        calls = [json.loads(line) for line in out.read_text().splitlines()]
        self.guard = [call for call in calls if "cheduled" in call["method"] or "schedule" in call["method"]]
        return [call["text"] for call in calls if call["method"] == "chat.postMessage"]

    def later(self, **time):
        """Go on in steps of an hour with a good round, and return every message on the way."""
        end, texts = self.now + timedelta(**time), []
        while self.now < end:
            self.now = min(end, self.now + timedelta(hours=1))
            self.watch("round", "ok")
            self.keep_guard()
            texts += self.watch("run")
        return texts

    def keep_guard(self):
        """The runs in between moved the alarm."""
        path = self.home / "demo-watch.json"
        state = json.loads(path.read_text())
        state["guard"]["at"] = text_of(self.now + timedelta(minutes=18))
        path.write_text(json.dumps(state))

    def ask(self, words, source="request", kind="request", status="sent", user=ADA, label="Ada (pro) · 5550101", age=1):
        self.count += 1
        self.rows["asked"].append({"source": source, "id": f"r{self.count}", "user": user, "thread": None, "kind": kind,
                                   "status": status, "words": words, "label": label, "at": text_of(self.now - timedelta(minutes=age))})

    def state(self):
        return json.loads((self.home / "demo-watch.json").read_text())

    def test_what_reaches_the_phone(self):
        for words, more, expected in (
            ("I need to speak with a representative", {}, "asks for a person"),
            ("Quiero hablar con una persona", {}, "asks for a person"),
            ("Chcę rozmawiać z człowiekiem", {}, "needs the team"),
            ("I sent an email requesting a cancellation and never heard back", {}, "asks for a person"),
            ("I want a refund and I want to talk to a person", {}, "asks for a person"),
            ("Please get back to me, I want a refund", {}, "asks for a person"),
            ("You charged me twice, refund one", {}, "writes about a charge"),
            ("I paid. Why is it asking me to upgrade", {}, "needs the team"),
            ("I want a refund", {}, None),
            ("Cancel my subscription", {}, None),
            ("Your service is so useless. How can I cancel my subscription and get a refund", {}, None),
            ("Quiero cancelar y hablar con una persona, por favor", {}, "asks for a person"),
            ("Je veux annuler (cancel) et parler à quelqu'un", {}, "asks for a person"),
            ("I cannot cancel, the cancel button does nothing", {}, "and writes more"),
            ("I want to cancel. I am locked out of my account", {}, "and writes more"),
            ("Cancel my account and delete all my data today", {}, "and writes more"),
            ("cancel it now or I sue you", {}, "asks for a person"),
            ("Please cancel, my card was stolen", {}, "and writes more"),
            ("I want a refund", {"status": "failed"}, "perhaps not in the Slack channel"),
            ("I want a refund", {"status": "sending", "age": 10}, "perhaps not in the Slack channel"),
            ("You are so useless", {"kind": "note"}, None),
            ("Someone please contact me", {"source": "feedback", "kind": "form"}, "asks for a person"),
            ("Love it, found Tokyo in a minute!", {"source": "feedback", "kind": "form"}, None),
            ("I was overcharged and never refunded", {"source": "reason", "kind": "cancel"}, "writes about a charge"),
            ("Talk to a person", {"label": "Tess (pro · test account)"}, None),
            ("Call me", {"source": "feedback", "kind": "form", "user": None, "label": None}, "asks for a person"),
        ):
            with self.subTest(words=words, **more):
                self.setUp()
                self.ask(words, **more)
                texts = self.watch("run")
                self.assertEqual(len(texts), 1 if expected else 0, texts)
                if expected:
                    self.assertIn(expected, texts[0])
                    self.assertIn(words, texts[0])
                self.assertEqual(self.watch("run"), [], "the second run repeats nothing")
                stays = expected and expected != "and writes more"
                self.assertEqual(len(self.state()["open"]), 1 if stays else 0)

    def test_a_post_on_its_way_waits_for_its_result(self):
        self.ask("Talk to a person", status="sending")
        self.assertEqual(self.watch("run"), [])
        self.rows["asked"][0]["status"] = "sent"
        self.assertEqual(len(self.watch("run")), 1)

    def test_the_first_run_sends_one_message_and_keeps_what_is_open(self):
        (self.home / "demo-watch.json").unlink()
        self.ask("Talk to a person", age=60)
        self.ask("Talk to a person", age=3 * 24 * 60, user=BEN, label="Ben (pro)")
        self.ask("I want to cancel. I am locked out of my account", age=600, user="00000000-0000-4000-8000-000000000003", label="Cora (pro)")
        texts = self.watch("run")
        self.assertEqual(len(texts), 1)
        now, older = texts[0].split("No reminder follows")
        self.assertIn("Ada", now)
        self.assertIn("Ben", older)
        self.assertIn("Cora", older)
        self.assertEqual([item["user"] for item in self.state()["open"]], [ADA])

    def test_a_failed_first_list_comes_again(self):
        (self.home / "demo-watch.json").unlink()
        self.ask("Talk to a person FAIL-THIS-SEND", age=60)
        self.ask("Talk to a person", age=3 * 24 * 60, user=BEN, label="Ben (pro)")
        self.assertEqual(self.watch("run", code=1), [])
        self.assertFalse((self.home / "demo-watch.json").exists())
        self.rows["asked"][0]["words"] = "Talk to a person"
        texts = self.watch("run")
        self.assertEqual(len(texts), 1)
        self.assertIn("Ada", texts[0])
        self.assertIn("Ben", texts[0])
        self.assertEqual(self.watch("run"), [])

    def test_the_first_run_sends_no_reminder_beside_its_list(self):
        (self.home / "demo-watch.json").unlink()
        self.ask("How do I get a refund? Nobody called me", age=21 * 60)  # The reminder time was an hour ago.
        self.ask("I was overcharged and never refunded", user=BEN, label="Ben (pro)")
        texts = self.watch("run")
        self.assertEqual(len(texts), 1)
        self.assertEqual([line.split()[1] for line in texts[0].splitlines() if "the rule is no refund" in line], ["Ada"])
        self.assertIn("Nobody answered yet", self.later(hours=4)[0])

    def test_two_messages_of_one_member_are_one_request(self):
        self.ask("Talk to a person")
        self.ask("Hello? Anybody there?")
        texts = self.watch("run")
        self.assertEqual(len(texts), 1)
        self.assertIn("Hello? Anybody there?", texts[0])
        self.ask("Please call me")
        self.assertIn("wrote again", self.watch("run")[0])
        self.assertEqual(len(self.state()["open"]), 1)

    def test_reminders_until_somebody_answers(self):
        self.ask("Talk to a person", age=0)  # 10 AM, so the 24 hours end at 10 AM. Four hours before is night.
        self.watch("run")
        self.assertEqual(self.later(hours=9), [])
        evening = self.later(hours=1)  # 8 PM.
        self.assertEqual(len(evening), 1)
        self.assertIn("Nobody answered yet*", evening[0])
        self.assertEqual(self.later(hours=13), [])
        self.assertIn("24 hours are over", self.later(hours=1)[0])
        self.assertEqual(len(self.later(hours=48)), 2, "one each day")
        self.rows["answers"] = [{"user": ADA, "way": "text", "words": "Hi Ada, how can we help?", "at": text_of(self.now)}]
        self.assertIn("Closed: Ada", self.watch("run")[0])
        self.assertEqual(self.later(hours=48), [])

    def test_what_closes_a_request(self):
        for way in ("reaction", "command", "an old text", "a text to another member"):
            with self.subTest(way):
                self.setUp()
                self.ask("Talk to a person")
                self.watch("run")
                if way == "reaction":
                    self.rows["reactions"] = self.state()["open"][0]["messages"]
                elif way == "command":
                    self.watch("answered", "ada", "Neema called")
                else:
                    self.rows["answers"] = [{"user": ADA if way == "an old text" else BEN, "way": "text", "words": "Hi",
                                             "at": text_of(self.now - timedelta(days=1 if way == "an old text" else 0))}]
                self.watch("run")
                self.assertEqual(len(self.state()["open"]), 0 if way in ("reaction", "command") else 1)

    def test_an_answer_closes_only_what_was_asked_before_it(self):
        """All of it in one run, as after a stop of the check."""
        self.ask("Talk to a person", age=32)
        self.rows["answers"] = [{"user": ADA, "way": "text", "words": "Hi Ada", "at": text_of(self.now - timedelta(minutes=13))}]
        self.ask("Nobody called. I am charged twice", age=3)
        self.assertNotIn("Closed", "".join(self.watch("run")))
        [item] = self.state()["open"]
        self.assertEqual(item["at"], self.rows["asked"][1]["at"], "the 24 hours start at the message without an answer")
        [reminder] = self.later(hours=10)
        self.assertIn("charged twice", reminder)
        self.assertNotIn("Talk to a person", reminder)

    def test_a_reaction_to_an_older_message_answers_nothing_new(self):
        self.ask("Talk to a person", age=5)
        self.watch("run")
        self.rows["reactions"] = self.state()["open"][0]["messages"]
        self.now += timedelta(minutes=3)
        self.ask("Nobody called", age=0)
        self.watch("run")
        [item] = self.state()["open"]
        self.assertEqual(item["at"], self.rows["asked"][0]["at"])
        self.rows["reactions"] = item["messages"]
        self.now += timedelta(minutes=3)
        self.assertIn("Closed", self.watch("run")[0])

    def test_one_failed_message_does_not_stop_the_next_member(self):
        self.ask("Talk to a person FAIL-THIS-SEND")
        self.ask("Talk to a person", user=BEN, label="Ben (pro)")
        texts = self.watch("run", code=1)
        self.assertEqual(len(texts), 1)
        self.assertIn("Ben", texts[0])
        self.rows["asked"][0]["words"] = "Talk to a person"
        self.assertIn("Ada", self.watch("run")[0])

    def test_an_empty_file_of_answers_stops_nothing(self):
        for name in ("demo-answered.jsonl", "demo-answered-taken.jsonl"):
            (self.home / name).write_text("")
        self.watch("run")
        self.watch("run")
        self.assertEqual(sorted(self.home.glob("demo-answered*")), [])

    def test_answered_refuses_a_wrong_name(self):
        self.assertIn("0 open requests", self.watch("answered", "Zoe", "called", code=2) or self.printed)

    def test_slack_sends_the_alarm_when_the_runs_stop(self):
        self.assertEqual([call["method"] for call in self.guard], ["chat.scheduleMessage"])
        self.watch("run")
        self.assertEqual(self.guard, [], "the alarm is far enough away")
        self.now += timedelta(minutes=6)
        self.watch("run")
        self.assertEqual([call["method"] for call in self.guard], ["chat.scheduleMessage", "chat.deleteScheduledMessage"])
        self.assertEqual(int(self.guard[0]["post_at"]), int((self.now + timedelta(minutes=20)).timestamp()))
        self.now += timedelta(hours=2)
        self.ask("Talk to a person", age=60)
        self.watch("round", "ok")
        texts = self.watch("run")
        self.assertIn("Talk to a person", texts[0])
        self.assertIn("works again", texts[1])

    def test_a_failed_read_does_not_count_as_a_run(self):
        before = self.state()
        self.now += timedelta(minutes=20)
        self.rows = {}
        self.watch("run", code=1)
        self.assertEqual(self.state(), before)

    def test_rounds_that_stop_or_fail_are_an_alarm(self):
        self.watch("round", "ok")
        self.now += timedelta(hours=2)
        self.keep_guard()
        self.watch("round", "failed", "Slack: channel_not_found")
        self.assertEqual(self.watch("run"), [])
        self.now += timedelta(hours=1)
        self.keep_guard()
        texts = self.watch("run")
        self.assertEqual(len(texts), 1)
        self.assertIn("channel_not_found", texts[0])
        self.assertEqual(self.watch("run"), [])
        self.watch("round", "ok")
        self.assertIn("again", self.watch("run")[0])

    def test_tell_sends_one_message(self):
        self.assertEqual(self.watch("tell", "DOUBLE CHARGE: Dev"), ["DOUBLE CHARGE: Dev"])

    def test_without_a_slack_user_nothing_starts(self):
        path = self.home / "demo-settings.json"
        settings = json.loads(path.read_text())
        path.write_text(json.dumps({**settings, "alarm": {"slackUser": "", "tokenSecret": "X"}}))
        self.watch("run", code=2)
        self.assertIn("alarm.slackUser", self.printed)


if __name__ == "__main__":
    unittest.main()
