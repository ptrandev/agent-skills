"""Exercise both takeover directions in a scratch Herdr Core session."""

import json
import shutil
import sys
import unittest
from datetime import datetime, timedelta, timezone

from scratch import BIN, ORCHESTRATOR, TASK, ScratchSession

sys.path.insert(0, str(BIN.parent / "lib"))
from usage import parse_usage  # noqa: E402


def usage_event(percent, date="", zone="UTC", middle=""):
    return text_event(
        "You are currently using your subscription to power your Claude Code usage\n\n"
        f"Current week (all models): {percent}% used{middle}"
        + (f" · resets {date} ({zone})" if date else "") + "\n"
        "Current week (Fable): 100% used · resets Dec 9, 3pm (UTC)\n"
    )


def text_event(report):
    message = {"content": [{"type": "text", "text": report}]}
    return json.dumps({"type": "assistant", "message": message})


class UsageTest(unittest.TestCase):
    def test_weekly_reset_is_source_time(self):
        # Claude Code 2.1.x before December 2026.
        now = datetime(2026, 12, 8, tzinfo=timezone.utc)
        reading = parse_usage(usage_event(99, "Dec 9, 3pm"), now)
        self.assertEqual(reading, {"used_percentage": 99, "resets_at": 1796828400})

    def test_extra_fields_and_named_time_zones(self):
        # Claude Code 2.1.353 adds "· day N of 7" and names the reader's IANA time zone.
        now = datetime(2026, 12, 19, 22, tzinfo=timezone.utc)
        expected = {"used_percentage": 85, "resets_at": int(datetime(2026, 12, 23, 15, tzinfo=timezone.utc).timestamp())}
        for date, zone in (("Dec 23, 3pm", "UTC"), ("Dec 23, 10am", "America/Toronto"),
                           ("Dec 23 at 10am", "America/Toronto"), ("Dec 23 at 10:00am", "America/New_York")):
            with self.subTest(date=date, zone=zone):
                self.assertEqual(parse_usage(usage_event(85, date, zone, " · day 4 of 7"), now), expected)

    def test_named_time_zone_follows_daylight_saving(self):
        now = datetime(2026, 6, 30, tzinfo=timezone.utc)
        reading = parse_usage(usage_event(98, "Jul 2 at 10:30am", "America/Toronto"), now)
        self.assertEqual(reading["resets_at"], datetime(2026, 7, 2, 14, 30, tzinfo=timezone.utc).timestamp())

    def test_time_alone_means_the_next_such_time(self):
        now = datetime(2026, 12, 19, 22, tzinfo=timezone.utc)  # 5pm in Toronto
        later = parse_usage(usage_event(98, "9pm", "America/Toronto"), now)
        tomorrow = parse_usage(usage_event(98, "10am", "America/Toronto"), now)
        self.assertEqual(later["resets_at"], datetime(2026, 12, 20, 2, tzinfo=timezone.utc).timestamp())
        self.assertEqual(tomorrow["resets_at"], datetime(2026, 12, 20, 15, tzinfo=timezone.utc).timestamp())

    def test_reset_time_can_be_empty_at_zero(self):
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        self.assertEqual(parse_usage(usage_event(0), now),
                         {"used_percentage": 0, "resets_at": None})
        self.assertEqual(parse_usage(usage_event(0, middle=" · day 1 of 7"), now),
                         {"used_percentage": 0, "resets_at": None})
        with self.assertRaisesRegex(ValueError, "weekly plan usage is unavailable"):
            parse_usage(usage_event(99), now)

    def test_reset_can_cross_into_a_new_year(self):
        now = datetime(2026, 12, 30, tzinfo=timezone.utc)
        named = parse_usage(usage_event(1, "Jan 2, 2027, 4am", "America/New_York"), datetime(2026, 12, 28, tzinfo=timezone.utc))
        self.assertEqual(named["resets_at"], datetime(2027, 1, 2, 9, tzinfo=timezone.utc).timestamp())
        reading = parse_usage(usage_event(99, "Jan 2, 3:12pm"), now)
        expected = datetime(2027, 1, 2, 15, 12, tzinfo=timezone.utc)
        self.assertEqual(reading["resets_at"], expected.timestamp())
        reading = parse_usage(usage_event(99, "Jan 2 at 10am", "America/Toronto"), now)
        self.assertEqual(reading["resets_at"], datetime(2027, 1, 2, 15, tzinfo=timezone.utc).timestamp())

    def test_malformed_output_is_unavailable(self):
        now = datetime(2026, 12, 19, 22, tzinfo=timezone.utc)
        events = [
            usage_event(85, "Dec 23, 10am", "Mars/Olympus_Mons"),
            usage_event(85, "Dec 23, 10am", "../../etc/passwd"),
            usage_event(85, "Dec 32, 10am"),
            usage_event(85, "Dce 23, 10am"),
            usage_event(85, "Dec 23, 13pm"),
            usage_event(85, "Dec 23, 10:75am"),
            usage_event(85, "Dec 23, 10am", "America/Toronto", " · resets Dec 24, 10am (UTC)"),
            usage_event(85, "next Tuesday"),
            usage_event(85, "Jan 9, 10am"),  # more than 8 days ahead
            usage_event(101, "Dec 23, 3pm"),
            text_event("Current week (all models): 85% used · day 4 of 7 · resets Dec 23 at 10am America/Toronto"),
            text_event("Current week (all models): eighty-five% used · resets Dec 23, 3pm (UTC)"),
            text_event("Current session: 85% used · resets 3pm (UTC)"),
            json.dumps({"type": "result", "result": "Current week (all models): 0% used"}),
        ]
        for event in events:
            with self.subTest(event=event):
                with self.assertRaisesRegex(ValueError, "weekly plan usage is unavailable"):
                    parse_usage(event, now)


@unittest.skipUnless(shutil.which("hc"), "Herdr Core (hc) is required")
class ScratchTakeoverTest(ScratchSession):
    def setUp(self):
        super().setUp()
        self.fail_launch = self.home / "fail-worker-launch"
        wrapper = self.stubs / "hc"
        wrapper.write_text(f"""#!/bin/sh
if [ "$1" = run ] && [ -e '{self.fail_launch}' ]; then
  case "$*" in *"--name worker "*) rm '{self.fail_launch}'; exit 39 ;; esac
fi
exec '{shutil.which('hc')}' "$@"
""")
        wrapper.chmod(0o700)

    def reading(self, percent, reset, profile=None):
        reset_text = reset.strftime("%b %d, %I:%M%p").lower().capitalize()
        name = f"usage.claude-{profile}.jsonl" if profile else "usage.jsonl"
        (self.home / name).write_text(usage_event(percent, reset_text) + "\n")
        shutil.rmtree(self.home / ".cache", ignore_errors=True)

    def test_auto_switch_and_reset(self):
        self.start_orchestrator()
        self.call("hc", "label", ORCHESTRATOR, "herdr.space=custom-orch", "herdr.tab=custom-tab")
        self.start_worker("worker", ORCHESTRATOR, "--ship")
        self.call("hc", "label", "worker", "herdr.space=existing-space", "herdr.tab=existing-tab")
        self.start_worker("child", "worker", "--unattended")
        names = (ORCHESTRATOR, "worker", "child")
        before = {name: self.get(name) for name in names}

        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        limit = now + timedelta(hours=1)
        self.reading(98, limit)
        self.fail_launch.touch()
        self.call(str(BIN / "herdr-takeover"), "--auto", exit_code=1)
        self.assertEqual(self.get("worker")["state"], "finished")
        self.call(str(BIN / "herdr-takeover"), "--auto")
        codex = {name: self.wait_for_agent(name) for name in names}
        self.assert_move(before, codex, "codex")
        self.assertIn("HERDR_AGENT=codex", self.config.read_text())
        default = self.start_worker("new-worker", ORCHESTRATOR)
        self.assertEqual(default["labels"]["herdr.agent"], "codex")
        log = self.dir / "takeover.log"
        previous_log = log.read_text()
        self.assertEqual(previous_log.count("selected codex"), 1)
        self.call(str(BIN / "herdr-takeover"), "--auto")
        self.assertEqual(log.read_text(), previous_log)
        self.assertEqual(self.get(ORCHESTRATOR)["address"], codex[ORCHESTRATOR]["address"])

        self.reading(1, limit + timedelta(days=7))
        self.call(str(BIN / "herdr-takeover"), "--auto")
        claude = {name: self.wait_for_agent(name) for name in names}
        self.assert_move(codex, claude, "claude")
        self.assertIn("HERDR_AGENT=claude", self.config.read_text())
        self.assertEqual(self.get("new-worker")["labels"]["herdr.agent"], "claude")
        self.assertEqual(self.start_worker("fresh", ORCHESTRATOR)["labels"]["herdr.agent"], "claude")
        self.assertEqual((self.dir / "agent").read_text(), "claude\n")
        state = json.loads((self.dir / "takeover-state.json").read_text())
        self.assertEqual(state["pending"], [])
        ledger = (self.dir / "ledger.md").read_text()
        self.assertIn("selected codex", ledger)
        self.assertIn("selected claude", ledger)
        previous_log = log.read_text()
        self.call(str(BIN / "herdr-takeover"), "--auto")
        self.assertEqual(log.read_text(), previous_log)

    def auto(self):
        self.call(str(BIN / "herdr-takeover"), "--auto")

    def app(self, name):
        return self.wait_for_agent(name)["status"]["app"]

    def test_order_is_team_then_ultra_then_chatgpt(self):
        self.start_orchestrator()
        before = self.start_worker("worker", ORCHESTRATOR, "--profile", "team")
        reset = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(hours=1)
        # One Claude login with room is enough to stay.
        for team, ultra in ((96, 89), (94, 96)):
            self.reading(team, reset, "team")
            self.reading(ultra, reset, "work")
            self.auto()
            self.assertEqual(self.get("worker")["address"], before["address"])

        # All plans are full: nothing moves, and the orchestrator gets one message.
        self.reading(95, reset, "team")
        (self.home / "codex-used").write_text("95")
        self.auto()
        self.auto()
        self.assertEqual(self.get("worker")["address"], before["address"])
        self.assertEqual((self.dir / "takeover.log").read_text().count("all plans are full"), 1)
        self.assertIn("HERDR_AGENT=claude", self.config.read_text())
        self.call(str(BIN / "herdr-takeover"), "worker", exit_code=1)
        self.call(str(BIN / "herdr-worker"), "--name", "paid", "--cwd", str(self.worktree), "--parent", ORCHESTRATOR,
                  "--on", "local", "--agent", "codex", TASK, exit_code=1)

        (self.home / "codex-used").write_text("10")
        self.auto()
        self.assertEqual((self.app(ORCHESTRATOR), self.app("worker")), ("codex", "codex"))
        self.assertIn("HERDR_AGENT=codex", self.config.read_text())

        # Only team has room: the worker goes back, and the orchestrator waits for ultra.
        self.reading(1, reset + timedelta(days=6), "team")
        self.auto()
        self.assertEqual((self.app(ORCHESTRATOR), self.app("worker")), ("codex", "claude-code"))
        self.assertEqual(self.get("worker")["labels"]["herdr.profile"], "team")
        self.assertIn("HERDR_AGENT=claude", self.config.read_text())
        self.assertEqual((self.dir / "agent").read_text(), "codex\n")
        self.reading(1, reset + timedelta(days=6), "work")
        self.auto()
        self.assertEqual(self.app(ORCHESTRATOR), "claude-code")
        self.assertEqual((self.dir / "agent").read_text(), "claude\n")

    def test_an_unknown_limit_moves_nothing(self):
        before = self.start_orchestrator()
        self.reading(99, datetime.now(timezone.utc) + timedelta(hours=1), "work")
        self.auto()
        self.assertEqual(self.get(ORCHESTRATOR)["address"], before["address"])

    def test_manual_switch_restores_missing_labels(self):
        self.start_orchestrator()
        self.call(str(BIN / "herdr-worker"), "--name", "worker", "--cwd", str(self.worktree),
                  "--parent", ORCHESTRATOR, "--on", "local", "--agent", "codex", "--hidden", TASK)
        self.call(str(BIN / "herdr-takeover"), "--to", "claude", "worker")
        labels = self.get("worker")["labels"]
        self.assertEqual(labels["herdr.agent"], "claude")
        self.assertEqual(labels["herdr.space"], "w-worker")
        self.assertEqual(labels["herdr.tab"], "w-worker-main")

    def test_codex_model_choice(self):
        self.start_orchestrator()
        for name, model, expected in (("tier", "sonnet", "gpt-6.2-sol"), ("chosen", "gpt-test-1", "gpt-test-1")):
            self.call(str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree), "--parent",
                      ORCHESTRATOR, "--on", "local", "--agent", "codex", "--model", model, "--hidden", TASK)
            term = self.get(name)
            self.assertEqual(term["argv"][term["argv"].index("-m") + 1], expected)
            self.assertEqual(term["labels"]["herdr.codex-model"], expected)

        # A Codex model id must not reach Claude after a takeover.
        self.call(str(BIN / "herdr-takeover"), "--to", "claude", "tier", "chosen")
        for name, model in (("tier", "sonnet"), ("chosen", "opus")):
            argv = self.get(name)["argv"]
            self.assertEqual(argv[argv.index("--model") + 1], model)

    def test_codex_worker_model_from_config(self):
        self.start_orchestrator()
        self.config.write_text(self.config.read_text() + "HERDR_CODEX_WORKER_MODEL=gpt-hard\n")
        for name, model, expected in (("hard", "opus", "gpt-hard"), ("routine", "sonnet", "gpt-6.2-sol"),
                                      ("full-id", "claude-sonnet-5-6", "gpt-6.2-sol"), ("chosen", "gpt-test-1", "gpt-test-1")):
            self.call(str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree), "--parent",
                      ORCHESTRATOR, "--on", "local", "--agent", "codex", "--model", model, "--hidden", TASK)
            term = self.get(name)
            self.assertEqual(term["argv"][term["argv"].index("-m") + 1], expected)

    def test_effort_of_a_worker(self):
        self.start_orchestrator()

        def start(name, *options, exit_code=0):
            self.call(str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree), "--parent",
                      ORCHESTRATOR, "--on", "local", "--hidden", *options, TASK, exit_code=exit_code)
            return self.get(name)["argv"] if not exit_code else None

        for effort in ("low", "medium", "high"):
            argv = start(f"claude-{effort}", "--effort", effort)
            self.assertEqual(argv[argv.index("--effort") + 1], effort)
            argv = start(f"codex-{effort}", "--agent", "codex", "--effort", effort)
            self.assertIn(f'model_reasoning_effort="{effort}"', argv)
        self.assertIn('model_reasoning_effort="high"', start("default", "--agent", "codex"))

        start("refused", "--effort", "max", "--why", "hard", exit_code=1)
        start("refused", "--effort", "xhigh", exit_code=1)
        start("refused", "--model", "sonnet", "--effort", "xhigh", "--why", "hard", exit_code=1)
        argv = start("rare", "--model", "opus", "--effort", "xhigh", "--why", "two tries failed")
        self.assertEqual(argv[argv.index("--effort") + 1], "xhigh")
        self.assertIn("because: two tries failed", argv[-1])
        self.call(str(BIN / "herdr-takeover"), "--to", "codex", "rare")
        argv = self.get("rare")["argv"]
        self.assertIn('model_reasoning_effort="xhigh"', argv)
        self.assertIn("because: two tries failed", argv[-1])

    def assert_move(self, before, after, target):
        for name, term in after.items():
            old = before[name]
            self.assertNotEqual(term["address"], old["address"])
            self.assertEqual(term["cwd"], old["cwd"])
            labels = term["labels"]
            self.assertEqual(labels["herdr.agent"], target)
            for label in ("herdr.space", "herdr.tab", "herdr.mode"):
                self.assertEqual(labels.get(label), old["labels"].get(label))
            file = self.dir / "takeover-handoffs" / f"{name}-{old['address']}.md"
            handoff = file.read_text()
            self.assertIn("review gate", handoff)
            self.assertIn(self.starts(old)[-1]["transcript"], handoff)
            self.assertNotIn("Wait for a review before release", handoff)
            if name != ORCHESTRATOR:
                prompt = term["argv"][-1]
                self.assertTrue(prompt.startswith(TASK + "\n\n---"))
                self.assertIn(str(file), prompt)

        # The orchestrator delegates on both agents, also right after a takeover.
        file = self.dir / "takeover-handoffs" / f"{ORCHESTRATOR}-{before[ORCHESTRATOR]['address']}.md"
        self.assertIn("Give unfinished work to a worker.", file.read_text())
        args = self.starts(after[ORCHESTRATOR])[-1]["args"]
        if target == "codex":
            [rule] = [arg for arg in args if arg.startswith("developer_instructions=")]
            self.assertIn("You delegate, and you do no other work.", rule)
        else:
            self.assertIn("--append-system-prompt-file", args)

        self.assertEqual(after["worker"]["parent"], after[ORCHESTRATOR]["address"])
        self.assertEqual(after["child"]["parent"], after["worker"]["address"])
        self.assertIn("Mode: ship.", after["worker"]["argv"][-1])
        self.assertIn("Mode: unattended.", after["child"]["argv"][-1])


if __name__ == "__main__":
    unittest.main()
