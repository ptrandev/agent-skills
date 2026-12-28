"""Bring back the orchestrator and workers in a scratch Herdr Core session."""

import json
import shutil
import unittest

from scratch import BIN, ORCHESTRATOR, TASK, ScratchSession


def option(args, name):
    return args[args.index(name) + 1]


@unittest.skipUnless(shutil.which("hc"), "Herdr Core (hc) is required")
class OrchestratorTest(ScratchSession):
    def ensure(self, *options):
        return self.call(str(BIN / "herdr-orchestrator"), *(options or ("--ensure",)))

    def bare_shell(self):
        """The orchestrator terminal as hc brings it back when it has no command to resume."""
        self.call("hc", "run", "--bg", "--keep", "--name", ORCHESTRATOR, "--cwd", str(self.dir),
                  "--label", "herdr.space=custom-orch", "--label", "herdr.agent=claude")
        self.wait_until("the shell prompt", lambda: self.get(ORCHESTRATOR).get("foreground"))
        return self.get(ORCHESTRATOR)

    def assert_orchestrator(self, start):
        self.assertEqual(start["agent"], "claude")
        self.assertEqual(start["cwd"], str(self.dir))
        self.assertEqual(start["profile"], str(self.home / ".claude-work"))
        self.assertEqual(start["memory"], str(self.home / "memory"))
        self.assertEqual(option(start["args"], "--model"), "claude-opus-5-5[1m]")
        self.assertEqual(option(start["args"], "--effort"), "medium")
        self.assertTrue(option(start["args"], "--settings").endswith("orchestrator-settings.json"))
        self.assertTrue(option(start["args"], "--append-system-prompt-file").endswith("herdr/orchestrator.md"))
        self.assertTrue(start["args"][-1].startswith("/orchestrator"))
        self.assertFalse(start["token"])

    def test_missing_terminal_starts_and_live_agent_stays(self):
        before = self.start_orchestrator()
        [start] = self.starts(before)
        self.assert_orchestrator(start)
        self.assertNotIn("--continue", start["args"])
        for options in ((), ("--ensure",), ("--agent", "codex", "--ensure")):
            self.assertIn("already runs", self.ensure(*options))
        after = self.get(ORCHESTRATOR)
        self.assertEqual((after["address"], after["pid"]), (before["address"], before["pid"]))
        self.assertEqual(len(self.starts(after)), 1)

        # A new terminal continues the last conversation.
        self.call("hc", "kill", ORCHESTRATOR)
        after = self.start_orchestrator()
        self.assertNotEqual(after["address"], before["address"])
        self.assertIn("--continue", self.starts(after)[0]["args"])
        self.assertEqual(self.starts(after)[0]["session"], start["session"])

    def test_bare_shell_gets_the_agent_in_place(self):
        session = self.starts(self.start_orchestrator())[0]["session"]
        self.call("hc", "kill", ORCHESTRATOR)
        self.call("hc", "rm", ORCHESTRATOR)
        for options in (("--ensure",), ()):
            with self.subTest(options=options):
                before = self.bare_shell()
                self.ensure(*options)
                after = self.wait_for_agent(ORCHESTRATOR)
                self.assertEqual((after["address"], after["pid"]), (before["address"], before["pid"]))
                self.assertEqual(after["labels"]["herdr.space"], "custom-orch")
                [start] = self.starts(after)
                self.assert_orchestrator(start)
                self.assertEqual(start["session"], session)
                self.assertIn("already runs", self.ensure())
                self.assertEqual(len(self.starts(after)), 1)
                self.call("hc", "kill", ORCHESTRATOR)
                self.call("hc", "rm", ORCHESTRATOR)

    def test_another_program_in_the_shell_stays(self):
        self.bare_shell()
        self.call("hc", "send", ORCHESTRATOR, "sleep 300")
        self.wait_until("the program", lambda: self.get(ORCHESTRATOR)["foreground"]["name"] == "sleep")
        before = self.get(ORCHESTRATOR)["foreground"]["pid"]
        self.assertIn("already runs", self.ensure())
        after = self.get(ORCHESTRATOR)
        self.assertEqual(after["foreground"]["pid"], before)
        self.assertEqual(self.starts(after), [])


@unittest.skipUnless(shutil.which("hc"), "Herdr Core (hc) is required")
class LostMachineTest(ScratchSession):
    def test_agents_come_back_once_in_their_terminals(self):
        before = {ORCHESTRATOR: self.start_orchestrator()}
        before["ship"] = self.start_worker("ship", ORCHESTRATOR, "--ship", "--model", "sonnet", "--effort", "low")
        before["codex"] = self.start_worker("codex", ORCHESTRATOR, "--agent", "codex", "--unattended")
        before["hidden"] = self.start_worker("hidden", "ship", "--hidden")
        exited = self.start_worker("exited", ORCHESTRATOR)
        self.call("hc", "keys", "exited", "ctrl+d")
        killed = self.start_worker("killed", ORCHESTRATOR)
        self.call("hc", "kill", "killed")
        self.wait_until("the exit", lambda: self.get("exited")["state"] == "finished")

        self.lose_machine()
        for name, old in before.items():
            with self.subTest(name=name):
                new = self.wait_for_agent(name, starts=2)
                for field in ("address", "labels", "parent", "cwd"):
                    self.assertEqual(new[field], old[field])
                first, second = self.starts(new)
                for field in ("agent", "session", "cwd", "profile"):
                    self.assertEqual(second[field], first[field])
                self.assertFalse(second["token"])
                if name == ORCHESTRATOR:
                    self.assert_same_flags(first, second, ["--continue"])
                    continue
                self.assertTrue(first["args"][-1].startswith(TASK))
                self.assertTrue(second["args"][-1].startswith("Herdr restarted this session"))
                resume = "resume" if name == "codex" else "--resume"
                self.assert_same_flags(first, second, [resume, first["session"]])
        self.assertIn("Report with: hc send ship ", self.starts(before["hidden"])[0]["args"][-1])
        self.assertIn("already runs", self.call(str(BIN / "herdr-orchestrator"), "--ensure"))
        for old in (exited, killed):
            self.assertEqual(self.get(old["address"])["state"], "finished")
            self.assertEqual(len(self.starts(old)), 1)

        # hc forgets the first command of a lost terminal. A takeover still finds the task.
        self.call(str(BIN / "herdr-takeover"), "--to", "codex", "ship")
        after = self.wait_for_agent("ship")
        prompt = self.starts(after)[0]["args"][-1]
        self.assertTrue(prompt.startswith(TASK + "\n\n---"))
        self.assertIn("Mode: ship.", prompt)
        handoff = (self.dir / "takeover-handoffs" / f"ship-{before['ship']['address']}.md").read_text()
        self.assertIn(self.starts(before["ship"])[0]["transcript"], handoff)

    def assert_same_flags(self, first, second, added):
        self.assertEqual(second["args"][:-1], first["args"][:-1] + added)

    def test_a_worker_without_a_conversation_gets_its_task_again(self):
        (self.home / "no-transcript").touch()
        self.start_worker("early", self.start_orchestrator()["address"])
        self.lose_machine()
        first, second = self.starts(self.wait_for_agent("early", starts=2))
        self.assertEqual(second["args"], first["args"])

    def test_takeover_leaves_a_worker_terminal_without_an_agent(self):
        self.start_orchestrator()
        self.call("hc", "run", "--bg", "--keep", "--name", "bare", "--cwd", str(self.worktree),
                  "--label", "herdr.worker=1", "--label", "herdr.agent=claude")
        self.wait_until("the shell prompt", lambda: self.get("bare").get("foreground"))
        before = self.get("bare")
        self.call(str(BIN / "herdr-takeover"), "--to", "codex", "--all")
        codex = self.wait_for_agent(ORCHESTRATOR)
        self.assertEqual(codex["labels"]["herdr.agent"], "codex")
        self.assertIn('model_reasoning_effort="medium"', self.starts(codex)[0]["args"])
        after = self.get("bare")
        self.assertEqual((after["address"], after["pid"]), (before["address"], before["pid"]))


if __name__ == "__main__":
    unittest.main()
