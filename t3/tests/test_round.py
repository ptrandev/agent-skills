"""t3-round: each step runs, also after one that failed."""

import shutil

from scratch import T3, ScratchHome

STEPS = ["t3-takeover --auto", "t3-timers", "t3-note --send", "t3-inbox --pass-on", "t3-orchestrator --watch"]


class Round(ScratchHome):
    def setUp(self):
        super().setUp()
        for name in ("t3-takeover", "t3-timers", "t3-note", "t3-inbox", "t3-orchestrator", "t3-hc", "t3-codex"):
            self.stub(name, f'echo "{name} $*" | sed "s/ $//" >>"{self.home}/steps"; [ "$FAILS" != {name} ]')
        self.stub("caffeinate", "")
        self.stub("timeout", 'shift 3; exec "$@"')

    def round(self, exit_code=0):
        output = self.run_script(T3 / "bin/t3-round", exit_code=exit_code).stdout
        steps = self.home / "steps"
        lines = steps.read_text().splitlines()
        steps.unlink()
        return lines, output

    def test_all_steps_in_order(self):
        lines, output = self.round()
        self.assertEqual(lines, STEPS)
        self.assertIn(", good", output)

    def test_a_step_that_fails_does_not_stop_the_next(self):
        self.env["FAILS"] = "t3-timers"
        lines, output = self.round(exit_code=1)
        self.assertEqual(lines, STEPS)
        self.assertIn("t3-timers ended with 1", output)

    def test_the_links_of_commands(self):
        """Only a link can lose its place. The codex of the laptop is a script of its own."""
        bin = self.home / ".local/bin"
        self.write(bin / "codex", "")
        (bin / "hc").symlink_to("t3-hc")
        self.assertEqual(self.round()[0], ["t3-hc on", *STEPS])

    def test_a_long_log_is_cut(self):
        if not shutil.which("sw_vers"):
            self.skipTest("only launchd needs it")
        log = self.write(self.home / ".herdr/logs/t3-orchestrator.log", "a line of the log\n" * 200_000)
        inode = log.stat().st_ino
        self.round()
        self.assertEqual((len(log.read_text().splitlines()), log.stat().st_ino), (5000, inode))
