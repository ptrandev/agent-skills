"""t3-inbox: what waits while Phillip is away, what passes, and how the orchestrator reads it."""

import json
import sqlite3
import time
import unittest
from datetime import datetime, timezone

from scratch import T3, ScratchHome

MINUTE = 60
AGENT = {"createdBy": "agent", "creationSource": "mcp", "senderThreadId": "w1"}
SCRIPT = {"createdBy": "agent", "creationSource": "mcp"}
TYPED = {"createdBy": "user", "creationSource": "web"}
FROM_AGENT = '[T3 Code: the agent in T3 thread "w1" sent this message, not the user.]\n\n'


def ago(seconds):
    return datetime.fromtimestamp(time.time() - seconds, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Inbox(ScratchHome):
    def setUp(self):
        super().setUp()
        self.folder = self.home / ".herdr/orchestrator"
        self.write(self.folder / "t3-thread", "me\n")
        self.projects(("p-shop", self.home / "Git/shop", None))
        self.stub_t3()
        self.count = 0
        self.row("threads", "w1", "fares")
        self.typed(30 * MINUTE)

    def row(self, table, *values):
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute(f"insert into orchestration_v2_projection_{table} values ({', '.join('?' * len(values))})", values)

    def message(self, text, fields, age=0, thread="me", key=None, run=None):
        self.count += 1
        self.row("messages", key or f"m{self.count}", thread, run or f"r{self.count}", "user", ago(age), json.dumps({"text": text, **fields}))

    def run_row(self, name, start, end=None, thread="me"):
        self.row("runs", name, thread, ago(start), None if end is None else ago(end), json.dumps({"startedAt": ago(start)}))

    def typed(self, age):
        self.message("Do this.", TYPED, age, run="typed")

    def test_messages_after_the_work_moved_away(self):
        self.write(self.home / ".config/herdr-core/local.env", "HERDR_ROLE=laptop\n")
        self.write(self.folder / "owner", "desktop 2027-01-03T00:00:00Z\n")
        self.message("A late report", AGENT)
        self.assertEqual(self.hook("A late report"), "held")
        late = self.home / ".herdr/move/late-messages.jsonl"
        self.assertEqual(json.loads(late.read_text())["text"], "A late report")
        self.message("I write here.", TYPED)
        self.assertEqual(self.hook("I write here."), "passed")
        self.assertFalse((self.folder / "inbox.jsonl").exists())
        self.write(self.folder / "owner", "laptop 2027-01-04T00:00:00Z\n")
        self.message("Automatic message from t3-move, not from Phillip. All work moved.", AGENT)
        self.assertEqual(self.hook("Automatic message from t3-move, not from Phillip. All work moved."), "passed")

    def hook(self, prompt, session="s1"):
        """Return "held", "passed", or the text that the hook adds."""
        data = json.dumps({"prompt": prompt, "session_id": session})
        out = self.run_script("bash", "-c", f"{T3}/bin/t3-inbox --hook <<'END'\n{data}\nEND").stdout
        if not out:
            return "passed"
        answer = json.loads(out)
        return "held" if answer.get("decision") == "block" else answer["hookSpecificOutput"]["additionalContext"]

    def send(self, text, fields=AGENT, before=FROM_AGENT, **options):
        self.message(text, fields, **options)
        return self.hook(before + text)

    def inbox(self, *args, exit_code=0):
        return self.run_script(T3 / "bin/t3-inbox", *args, exit_code=exit_code).stdout

    def open(self):
        path = self.folder / "inbox.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_every_sender_is_held(self):
        server = {"createdBy": "agent", "creationSource": "server", "notification": {"source": {"kind": "monitor"}}}
        for name, fields, before, key, sender in (
            ("a worker", AGENT, FROM_AGENT, None, "fares"),
            ("a script", SCRIPT, "[T3 Code: this message came through T3 Code's tools, not from the user.]\n\n", None, "a script"),
            ("a timer", {**TYPED, "scheduledTaskId": "herdr-timer:a:1"}, "", None, "the timer herdr-timer:a:1"),
            ("hc send", {"createdBy": "user", "creationSource": "server"}, "", "herdr:1", "hc send"),
            ("a pull request", server, "", None, "a script"),
        ):
            with self.subTest(name):
                self.assertEqual(self.send(f"From {name}.\nLine 2.", fields, before, key=key), "held")
                self.assertEqual((self.open()[-1]["from"], self.open()[-1]["text"]), (sender, f"From {name}.\nLine 2."))
        self.row("provider_threads", "me", json.dumps({"nativeThreadRef": {"nativeId": "mine"}}))
        self.assertEqual(self.hook("<task-notification>done</task-notification>", "mine"), "held")
        self.assertEqual(self.hook("<task-notification>done</task-notification>", "other"), "passed")
        self.assertEqual([entry["n"] for entry in self.open()], [1, 2, 3, 4, 5, 6])
        self.assertEqual((self.folder / "inbox.jsonl").stat().st_mode & 0o777, 0o600)

    def test_what_passes(self):
        for name, args in (
            ("Phillip", ("Do that.", TYPED, "")),
            ("an emergency", ("EMERGENCY: members lose data.",)),
            ("an emergency of a relay", ("[Herdr relay] EMERGENCY: members lose data.",)),
            ("a login move", ("You moved to the login ultra, because of x.", SCRIPT)),
            ("a handoff", ("Automatic message from t3-orchestrator, not from Phillip. You move.", SCRIPT)),
            ("an unknown source", ("Continue.", {"createdBy": "agent", "creationSource": "new"}, "")),
        ):
            with self.subTest(name):
                self.message("Old.", TYPED, 30 * MINUTE)
                self.assertEqual(self.send(*args), "passed")
                self.assertEqual(self.open(), [])
        self.typed(0)
        self.assertEqual(self.hook("A message that is not in the database"), "passed")

    def test_the_texts_of_a_login_move(self):
        """The inbox knows them by their first words, so t3-orchestrator must keep these."""
        script = (T3 / "bin/t3-orchestrator").read_text()
        for words in ('f"Automatic message from t3-orchestrator,', 'f"You moved to the login '):
            self.assertIn(words, script)

    def test_when_he_is_here(self):
        self.typed(19 * MINUTE)
        self.assertEqual(self.send("a"), "passed")
        self.assertEqual(self.inbox("--away"), "here\n")

    def test_the_answer_to_him_ended_a_moment_ago(self):
        self.run_row("typed", 30 * MINUTE, 10 * MINUTE)
        self.assertEqual(self.send("a"), "passed")

    def test_a_running_turn(self):
        self.run_row("typed", 40 * MINUTE)
        self.assertEqual(self.send("a", run="typed"), "passed")

    def test_the_turn_of_the_held_message_itself(self):
        self.run_row("r-new", 1)
        self.assertEqual(self.send("a", run="r-new"), "held")
        self.run_row("r-lost", 13 * 3600)
        self.assertEqual(self.send("b"), "held")
        self.assertEqual(self.inbox("--away"), "away\n")

    def test_the_same_message_comes_in_once(self):
        self.send("a", key="same")
        self.assertEqual(self.hook(FROM_AGENT + "a"), "held")
        self.assertEqual(len(self.open()), 1)

    def test_an_error_lets_the_message_through(self):
        (self.home / ".t3/userdata/statev2.sqlite").write_text("broken")
        self.assertEqual(self.hook("x"), "passed")
        self.assertIn("DatabaseError", (self.folder / "inbox-errors.log").read_text())
        (self.folder / "t3-thread").unlink()
        self.assertEqual(self.hook("x"), "passed")

    def test_read_and_done(self):
        self.send("The release is live.")
        self.send("DECISION FOR PHILLIP: A or B.")
        self.send("See https://x.test/?a=1 for it.")
        self.threads({"threadId": "me", "status": "running"}, {"threadId": "w2", "title": "reader", "status": "running"},
                     {"threadId": "w3", "title": "idle one"})
        self.write(self.folder / "digest.md", f"- {ago(0)} goal [for Phillip]: 97%\n- {ago(-5)} inbox: fares is settled\n")
        self.assertIn("The inbox holds 3 messages", hint := self.send("What is new?", TYPED, ""))
        self.assertIn("1 of them with a question", hint)
        time.sleep(1.1)  # The digest has whole seconds.
        text = self.inbox()
        order = [text.index(part) for part in ("### 2. fares (w1)", "### 1. fares", "### 3. fares", "- goal: 97%",
                                               "- inbox: fares is settled", "- reader: running", "t3-inbox --done 3")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("idle one", text)
        self.assertEqual(len(self.open()), 3)  # A read alone loses nothing.
        self.typed(30 * MINUTE)
        with sqlite3.connect(self.home / ".t3/userdata/statev2.sqlite") as db:
            db.execute("delete from orchestration_v2_projection_messages where json_extract(payload_json, '$.text') = 'What is new?'")
        self.send("It came after the read.")
        self.assertIn("3 entries handled, 1 open", self.inbox("--done", "3"))
        self.assertEqual([entry["n"] for entry in self.open()], [4])
        handled = (self.folder / "inbox-handled.jsonl").read_text()
        self.assertEqual(handled.count('"handled"'), 3)
        self.inbox("--done", "4")
        self.assertNotIn("goal: 97%", self.inbox())
        self.send("Next.")
        self.assertEqual(self.open()[0]["n"], 5)

    def test_a_long_inbox_comes_in_parts(self):
        for name in "abc":
            self.send(name * 12_000)
        text = self.inbox()
        self.assertIn("3 open entries. This part has the oldest 2.", text)
        self.assertIn("t3-inbox --done 2", text)
        self.assertLess(len(text), 30_000)

    def test_pass_on(self):
        self.threads({"threadId": "r", "title": "routines"})
        self.inbox("--pass-on")
        self.assertEqual(self.t3_calls("send"), [])
        self.send("a")
        self.inbox("--pass-on")
        (call,) = self.t3_calls("send")
        self.assertEqual(call[:2], ["r", "--fresh"])
        self.assertIn("t3-inbox --from 1", call[2])
        self.send("b")
        self.inbox("--pass-on")
        self.assertEqual(self.t3_calls("send"), [])  # At most once an hour.
        path = self.folder / "inbox-state.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "passed_at": 0}))
        self.assertIn("### 2.", self.inbox("--from", "2"))
        self.assertNotIn("### 1.", self.inbox("--from", "2"))
        self.typed(0)
        self.inbox("--pass-on")
        self.assertEqual(self.t3_calls("send"), [])  # Now the orchestrator handles them.

    def test_another_machine(self):
        (self.folder / "t3-thread").unlink()
        self.inbox(exit_code=1)


if __name__ == "__main__":
    unittest.main()
