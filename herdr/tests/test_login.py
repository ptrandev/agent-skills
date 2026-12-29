"""Move the orchestrator between the Claude logins in a scratch Herdr Core session."""

import json
import shutil
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

from scratch import BIN, ORCHESTRATOR, ScratchSession

sys.path.insert(0, str(BIN.parent / "lib"))
from login import decide, input_box  # noqa: E402
from usage import session_window  # noqa: E402

LOGIN = str(BIN / "herdr-orchestrator-login")
NOW = 1_800_000_000


def use(week, window=0, minutes=120):
    return {"used_percentage": week, "resets_at": NOW + 86400, "session_percentage": window,
            "session_resets_at": NOW + minutes * 60}


class RuleTest(unittest.TestCase):
    def target(self, login, team, ultra, stopped=False):
        return decide(login, team, ultra, stopped, NOW)[:2]

    def test_team_to_ultra(self):
        for team, ultra, stopped, expected in (
            (use(94), use(2), False, None),
            (use(95), use(2), False, "ultra"),
            (use(95), use(90), False, None),  # The rest of ultra is for Chrome and Google Calendar.
            (use(95), use(2, 90), False, None),
            (use(95), None, False, None),
            (use(50, 95, 31), use(2), False, "ultra"),
            (use(50, 95, 29), use(2), False, None),
            (use(50, 100, 29), use(2), True, "ultra"),
            (None, use(2), False, None),
            (None, use(2), True, "ultra"),
            (use(1), use(2), True, None),  # The notice is still on the screen after the reset.
        ):
            with self.subTest(team=team, ultra=ultra, stopped=stopped):
                self.assertEqual(self.target("team", team, ultra, stopped), (expected, bool(expected)))

    def test_ultra_to_team(self):
        self.assertEqual(self.target("ultra", use(50), use(0)), ("team", False))
        self.assertEqual(self.target("ultra", use(85), use(0)), (None, False))
        self.assertEqual(self.target("ultra", use(94), use(90)), ("team", True))
        self.assertEqual(self.target("ultra", use(99), use(99)), (None, False))
        self.assertEqual(self.target("ultra", use(99), None), (None, False))

    def test_input_box(self):
        rule, named = "─" * 40, "─" * 30 + " orchestrator ─"
        self.assertEqual(input_box(f"text\n{named}\n❯\xa0\n{rule}\n  bypass"), "")
        self.assertEqual(input_box(f"{rule}\n❯\xa0two\n  lines\n{rule}"), "two lines")
        self.assertIsNone(input_box(f"{rule}\n Trust this folder?\n ❯ No"))

    def test_five_hour_window(self):
        def event(line):
            return json.dumps({"type": "assistant", "message": {"content": [{"text": line}]}})
        now = datetime(2026, 12, 29, tzinfo=timezone.utc)
        line = "Current session: 98% used · 22m of 5h · resets Dec 28, 11:50pm (America/New_York)"
        self.assertEqual(session_window(event(line), now), (98, datetime(2026, 12, 29, 4, 50, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(session_window(event("Current session: 98% used"), now), (98, None))
        self.assertEqual(session_window(event("Current week: 1% used"), now), (0, None))


@unittest.skipUnless(shutil.which("hc"), "Herdr Core (hc) is required")
class MoveTest(ScratchSession):
    def setUp(self):
        super().setUp()
        self.before = self.start_orchestrator()
        self.wait_until("hc sees the agent in front", self.in_front)
        self.first = self.starts(self.before)[0]

    def in_front(self):
        return "runs on" in self.call(LOGIN, "--dry-run")

    def usage(self, ultra, team):
        reset = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%b %d, %I:%M%p")
        for folder, week in (("work", ultra), ("team", team)):
            text = f"Current week (all models): {week}% used · resets {reset} (UTC)\n"
            event = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
            (self.home / f"usage.claude-{folder}.jsonl").write_text(json.dumps(event) + "\n")
        shutil.rmtree(self.home / ".cache", ignore_errors=True)

    def last_start(self, count):
        after = self.wait_for_agent(ORCHESTRATOR, starts=count)
        self.wait_until("hc sees the agent in front", self.in_front)
        self.assertEqual(after["address"], self.before["address"])
        return self.starts(after)[-1]

    def messages(self):
        path = self.home / "messages.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_full_week_moves_to_team_and_back_without_a_lost_message(self):
        self.usage(80, 96)
        self.assertIn("ultra has room", self.call(LOGIN, "--auto"))
        self.usage(98, 96)
        self.assertIn("team has no room", self.call(LOGIN, "--auto"))
        self.usage(98, 2)
        self.assertIn("moves it to team", self.call(LOGIN, "--dry-run"))
        self.assertEqual(self.messages(), [])

        worker = self.start_worker("worker", ORCHESTRATOR)
        senders = subprocess.Popen(
            ("sh", "-c", f"for i in 1 2 3 4 5 6 7 8 9; do (hc send {ORCHESTRATOR} report-$i || echo lost) & sleep 1; done; wait"),
            env=self.env, stdout=subprocess.PIPE, text=True)
        ensure = subprocess.Popen(("sh", "-c", f"for i in $(seq 20); do '{BIN}/herdr-orchestrator' --ensure; sleep 0.4; done"),
                                  env=self.env, stdout=subprocess.PIPE, text=True)
        self.assertIn("from ultra to team", self.call(LOGIN, "--auto"))
        self.assertNotIn("lost", senders.communicate(timeout=60)[0])
        self.assertNotIn("started", ensure.communicate(timeout=60)[0])
        start = self.last_start(2)
        self.assertEqual(len(self.starts(self.before)), 2)
        self.assertEqual(start["profile"], str(self.home / ".claude-team"))
        self.assertEqual(start["memory"], self.first["memory"])
        self.assertNotIn("--resume", start["args"])
        self.assertNotIn("--continue", start["args"])
        self.assertIn("Set the timers from timers.md", start["args"][-1])
        self.assertIn("Read takeover.md", start["args"][-1])
        self.assertEqual(self.get("worker")["parent"], worker["parent"])
        takeover = (self.dir / "takeover.md").read_text()
        self.assertIn("login-handoff.md", takeover)
        self.assertNotIn(self.first["transcript"], takeover)
        self.wait_until("all reports", lambda: sum("report-" in row["text"] for row in self.messages()) >= 9)
        texts = [row["text"] for row in self.messages()]
        for number in range(1, 10):
            self.assertEqual(sum(f"report-{number}" in text for text in texts), 1)
        self.assertTrue(any("report-" in row["text"] and row["session"] == start["session"] for row in self.messages()))

        # A crash starts it again with the same login.
        self.lose_machine()
        again = self.last_start(3)
        self.assertEqual((again["profile"], again["session"]), (start["profile"], start["session"]))

        self.usage(1, 40)
        self.assertIn("team has room", self.call(LOGIN, "--auto"))
        self.assertIn("from team to ultra", self.call(LOGIN, "--to", "ultra"))
        back = self.last_start(4)
        self.assertEqual((back["profile"], back["session"]), (self.first["profile"], self.first["session"]))
        self.assertIn("ledger", (self.dir / "ledger.md").read_text().lower())
        self.assertIn("team has room again, but", self.call(LOGIN, "--auto"))  # It goes back when it is quiet.

    def test_an_unsent_draft_waits_and_then_goes_along(self):
        self.usage(98, 2)
        self.call("hc", "keys", ORCHESTRATOR, "h", "i")
        state = {"asked": {"target": "team", "at": time.time() - 60}}
        (self.dir / "login-state.json").write_text(json.dumps(state))
        (self.dir / "login-handoff.md").write_text("Notes\n")
        self.assertIn("unsent draft", self.call(LOGIN, "--auto"))
        self.assertIn("❯ hi", self.call("hc", "read", ORCHESTRATOR))
        self.assertEqual(len(self.starts(self.before)), 1)
        state["asked"]["at"] -= 3600
        (self.dir / "login-state.json").write_text(json.dumps(state))
        self.assertIn("from ultra to team", self.call(LOGIN, "--auto"))
        self.last_start(2)
        self.assertIn("Show it to him: hi", (self.dir / "takeover.md").read_text())

    def test_a_login_that_does_not_start_goes_back(self):
        self.usage(98, 2)
        (self.home / ".claude-team").mkdir(exist_ok=True)
        (self.home / ".claude-team/broken").touch()
        self.env["HERDR_LOGIN_START_WAIT"] = "4"
        self.call(LOGIN, "--auto", exit_code=1)
        start = self.last_start(2)
        self.assertEqual((start["profile"], start["session"]), (self.first["profile"], self.first["session"]))
        self.assertFalse((self.dir / "takeover.md").exists())
        self.wait_until("the message", lambda: any("the move to team failed" in row["text"] for row in self.messages()))
        self.assertIn("failed less than 30 minutes ago", self.call(LOGIN, "--auto"))


if __name__ == "__main__":
    unittest.main()
