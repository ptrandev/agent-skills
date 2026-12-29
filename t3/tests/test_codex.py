"""t3-codex: a test run stops at its share of the ChatGPT plan, and everything else reaches codex unchanged."""

from scratch import HERDR, T3, ScratchHome


class FrontOfCodex(ScratchHome):
    def setUp(self):
        super().setUp()
        self.bin = self.home / ".local/bin"
        self.env["PATH"] = f"{self.bin}:{self.env['PATH']}"
        self.plan(10)
        self.write(self.bin / "t3-codex", (T3 / "bin/t3-codex").read_text(), 0o755)
        (self.bin / "codex").symlink_to(self.home / "real/codex")
        (self.bin / "herdr-claude-usage").symlink_to(HERDR / "bin/herdr-claude-usage")
        self.run_script(self.bin / "t3-codex", "on")

    def plan(self, used, allowed="true"):
        """A stand-in for codex that answers the limit of the plan, and counts these questions."""
        answer = f'{{"id":1,"result":{{"ordinaryUsageAllowed":{allowed},"rateLimits":{{"primary":{{"usedPercent":{used}}}}}}}}}'
        self.write(self.home / "real/codex", f"""#!/bin/sh
[ "$1" = app-server ] || {{ echo "real $*"; exit 0; }}
echo x >>"{self.home}/asked"
echo '{answer}'
""", 0o755)
        (self.home / ".cache/herdr/codex-tests-room.json").unlink(missing_ok=True)

    def codex(self, *args, exit_code=0):
        return self.run_script(self.bin / "codex", *args, exit_code=exit_code)

    def test_a_test_run_stops_at_half_of_the_plan(self):
        self.assertEqual(self.codex("exec", "-m", "x", "-").stdout, "real exec -m x -\n")
        self.plan(50)
        for args in (("exec", "-"), ("-m", "x", "exec", "-"), ("e", "-")):
            result = self.codex(*args, exit_code=3)
            self.assertEqual(result.stdout, "")
            self.assertIn("50% of the plan used (test runs stop at 50%)", result.stderr)

    def test_real_work_uses_the_plan_but_no_paid_credits(self):
        self.env["CODEX_WORK"] = "1"
        self.plan(80)
        self.codex("exec", "-")
        for used, allowed in ((95, "true"), (20, "false")):
            self.plan(used, allowed)
            self.codex("exec", "-", exit_code=3)

    def test_everything_else_passes_without_a_question(self):
        self.plan(100)
        for args in (("review",), ("resume", "exec"), ("--version",), ()):
            self.assertEqual(self.codex(*args).stdout, f"real {' '.join(args)}\n")
        self.assertFalse((self.home / "asked").exists())

    def test_many_cases_ask_once_a_minute(self):
        for _ in range(5):
            self.codex("exec", "-")
        self.assertEqual((self.home / "asked").read_text(), "x\n")

    def test_an_unreadable_plan_refuses(self):
        self.plan('"?"')
        self.codex("exec", "-", exit_code=3)

    def test_on_again_after_an_update_and_off(self):
        link = self.bin / "codex"
        link.unlink()
        link.symlink_to(self.home / "real/codex")
        for _ in range(2):  # A second run must not make codex call itself.
            self.run_script(self.bin / "t3-codex", "on")
        self.plan(100)
        self.codex("exec", "-", exit_code=3)
        self.run_script(self.bin / "t3-codex", "off")
        self.assertEqual(self.codex("exec", "-").stdout, "real exec -\n")


if __name__ == "__main__":
    import unittest
    unittest.main()
