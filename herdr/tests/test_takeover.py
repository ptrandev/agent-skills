"""Exercise both takeover directions in a scratch Herdr Core session."""

import json
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


BIN = Path(__file__).resolve().parents[1] / "bin"
parse_usage = runpy.run_path(str(BIN / "herdr-claude-usage"))["parse_usage"]
TASK = "Preserve the release review gate. Ask Phillip before public release."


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
class ScratchTakeoverTest(unittest.TestCase):
    def setUp(self):
        scratch = self.enter_temp()
        runtime = self.enter_temp()
        self.dir = scratch / "orchestrator"
        self.dir.mkdir()
        self.config = scratch / "local.env"
        self.config.write_text("HERDR_ROLE=desktop\nHERDR_AGENT=claude\n")
        stubs = scratch / "stub-bin"
        stubs.mkdir()
        self.fail_launch = scratch / "fail-worker-launch"
        self.fixture = scratch / "usage.jsonl"
        self.transcripts = {}
        for command in ("claude", "codex"):
            relative = (".claude-work/projects/session.jsonl" if command == "claude"
                        else "sessions/rollout-scratch.jsonl")
            transcript = scratch / relative
            transcript.parent.mkdir(parents=True)
            transcript.write_text('{"type":"user","message":"Wait for a review before release."}\n')
            self.transcripts[command] = transcript
            executable = stubs / command
            executable.write_text(
                "#!/bin/sh\n"
                f'case " $* " in *" --print "*) exec cat "{self.fixture}";; esac\n'
                f'exec 8<"{transcript}"\n'
                'exec sleep 300\n'
            )
            executable.chmod(0o700)

        self.env = {key: value for key, value in os.environ.items()
                    if key not in ("HC_TERMINAL_ID", "HC_SOCKET", "HC_SESSION")}
        self.env.update({
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "HC_SESSION": f"switch-{runtime.name[-8:]}",
            "XDG_CONFIG_HOME": str(scratch / "config"),
            "XDG_STATE_HOME": str(scratch / "state"),
            "XDG_RUNTIME_DIR": str(runtime),
            "HERDR_ORCHESTRATOR_NAME": "scratch-orchestrator",
            "HERDR_ORCHESTRATOR_DIR": str(self.dir),
            "HERDR_LOCAL_ENV": str(self.config),
            "HERDR_MEMORY_DIR": str(scratch / "memory"),
        })

        # Keep hc real. Substitute inert agents at its run boundary, because hc
        # puts the login shell's PATH before the test's PATH for new programs.
        wrapper = stubs / "hc"
        wrapper.write_text(f"""#!/usr/bin/env python3
import os
import sys
from pathlib import Path
argv = sys.argv[1:]
if argv and argv[0] == 'run':
    fail_launch = Path({str(self.fail_launch)!r})
    if fail_launch.exists() and argv[argv.index('--name') + 1] == 'worker':
        fail_launch.unlink()
        sys.exit(39)
    start = argv.index('--') + 1
    for index in range(start, len(argv) - 1):
        if argv[index] in ('claude', 'codex'):
            argv[index] = {str(stubs)!r} + '/' + argv[index]
            break
os.execv({shutil.which('hc')!r}, ['hc', *argv])
""")
        wrapper.chmod(0o700)

        self.assertEqual(json.loads(self.call("hc", "ls", "--json"))["terminals"], [])
        self.addCleanup(self.call, "hc", "server", "stop")
        self.worktree = scratch / "work"
        self.worktree.mkdir()

    def enter_temp(self):
        directory = tempfile.TemporaryDirectory(prefix="ht-")
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def call(self, *args, exit_code=0):
        result = subprocess.run(args, env=self.env, cwd=self.worktree if hasattr(self, "worktree") else None,
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, exit_code, result.stderr)
        return result.stdout

    def get(self, name):
        return json.loads(self.call("hc", "get", name, "--json"))

    def start_worker(self, name, parent, mode="--attended"):
        args = [str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree),
                "--parent", parent, "--on", "local"]
        if mode != "--attended":
            args.append(mode)
        self.call(*args, TASK)
        return self.get(name)

    def reading(self, percent, reset):
        reset_text = reset.strftime("%b %d, %I:%M%p").lower().capitalize()
        self.fixture.write_text(usage_event(percent, reset_text) + "\n")

    def test_auto_switch_and_reset(self):
        orchestrator = "scratch-orchestrator"
        self.call(str(BIN / "herdr-orchestrator"), "--ensure")
        self.call("hc", "label", orchestrator, "herdr.space=custom-orch", "herdr.tab=custom-tab")
        self.start_worker("worker", orchestrator, "--ship")
        self.call("hc", "label", "worker", "herdr.space=existing-space", "herdr.tab=existing-tab")
        self.start_worker("child", "worker", "--unattended")
        names = (orchestrator, "worker", "child")
        before = {name: self.get(name) for name in names}

        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        limit = now + timedelta(hours=1)
        self.reading(98, limit)
        self.fail_launch.touch()
        self.call(str(BIN / "herdr-takeover"), "--auto", exit_code=1)
        self.assertEqual(self.get("worker")["state"], "finished")
        self.call(str(BIN / "herdr-takeover"), "--auto")
        codex = {name: self.get(name) for name in names}
        self.assert_move(before, codex, "codex")
        self.assertIn("HERDR_AGENT=codex", self.config.read_text())
        default = self.start_worker("new-worker", orchestrator)
        self.assertEqual(default["labels"]["herdr.agent"], "codex")
        log = self.dir / "takeover.log"
        previous_log = log.read_text()
        self.assertEqual(previous_log.count("selected codex"), 1)
        self.call(str(BIN / "herdr-takeover"), "--auto")
        self.assertEqual(log.read_text(), previous_log)
        self.assertEqual(self.get(orchestrator)["address"], codex[orchestrator]["address"])

        self.reading(1, limit + timedelta(days=7))
        self.call(str(BIN / "herdr-takeover"), "--auto")
        claude = {name: self.get(name) for name in names}
        self.assert_move(codex, claude, "claude")
        self.assertIn("HERDR_AGENT=claude", self.config.read_text())
        self.assertEqual(self.get("new-worker")["labels"]["herdr.agent"], "claude")
        self.assertEqual(self.start_worker("fresh", orchestrator)["labels"]["herdr.agent"], "claude")
        self.assertEqual((self.dir / "agent").read_text(), "claude\n")
        state = json.loads((self.dir / "takeover-state.json").read_text())
        self.assertEqual(state["resets_at"], (limit + timedelta(days=7)).timestamp())
        self.assertEqual(state["pending"], [])
        ledger = (self.dir / "ledger.md").read_text()
        self.assertIn("selected codex", ledger)
        self.assertIn("selected claude", ledger)
        previous_log = log.read_text()
        self.call(str(BIN / "herdr-takeover"), "--auto")
        self.assertEqual(log.read_text(), previous_log)

    def test_manual_switch_restores_missing_labels(self):
        orchestrator = "scratch-orchestrator"
        self.call(str(BIN / "herdr-orchestrator"), "--ensure")
        self.call(str(BIN / "herdr-worker"), "--name", "worker", "--cwd", str(self.worktree),
                  "--parent", orchestrator, "--on", "local", "--agent", "codex", "--hidden", TASK)
        self.call(str(BIN / "herdr-takeover"), "--to", "claude", "worker")
        labels = self.get("worker")["labels"]
        self.assertEqual(labels["herdr.agent"], "claude")
        self.assertEqual(labels["herdr.space"], "w-worker")
        self.assertEqual(labels["herdr.tab"], "w-worker-main")

    def test_codex_model_choice(self):
        orchestrator = "scratch-orchestrator"
        self.call(str(BIN / "herdr-orchestrator"), "--ensure")
        for name, model, expected in (("tier", "sonnet", "gpt-6.2-sol"), ("chosen", "gpt-test-1", "gpt-test-1")):
            self.call(str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree), "--parent",
                      orchestrator, "--on", "local", "--agent", "codex", "--model", model, "--hidden", TASK)
            term = self.get(name)
            self.assertEqual(term["argv"][term["argv"].index("-m") + 1], expected)
            self.assertEqual(term["labels"]["herdr.codex-model"], expected)

        # A Codex model id must not reach Claude after a takeover.
        self.call(str(BIN / "herdr-takeover"), "--to", "claude", "tier", "chosen")
        for name, model in (("tier", "sonnet"), ("chosen", "opus")):
            argv = self.get(name)["argv"]
            self.assertEqual(argv[argv.index("--model") + 1], model)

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
            self.assertIn(str(self.transcripts[old["labels"]["herdr.agent"]]), handoff)
            self.assertNotIn("Wait for a review before release", handoff)
            if name != "scratch-orchestrator":
                prompt = term["argv"][-1]
                self.assertTrue(prompt.startswith(TASK + "\n\n---"))
                self.assertIn(str(file), prompt)

        self.assertEqual(after["worker"]["parent"], after["scratch-orchestrator"]["address"])
        self.assertEqual(after["child"]["parent"], after["worker"]["address"])
        self.assertIn("Mode: ship.", after["worker"]["argv"][-1])
        self.assertIn("Mode: unattended.", after["child"]["argv"][-1])


if __name__ == "__main__":
    unittest.main()
