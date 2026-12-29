"""The setup of the member issue workflow: a new folder, a second run, and a folder with live data."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
HEAD = "| name | when | repeat | to | prompt |"


class Flow(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve() / "home"

    def flow(self, *args, code=0):
        run = subprocess.run(["node", SKILL / "scripts/flow.mjs", *args], capture_output=True, text=True,
                             env={**os.environ, "HOME": str(self.home)}, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def setup_demo(self, **kwargs):
        return self.flow("setup", "--home", str(self.home), "--name", "demo",
                         "--settings", str(SKILL / "dry-run/settings.json"), **kwargs)

    def files(self):
        return {str(path.relative_to(self.home)): path.read_text() for path in self.home.rglob("*") if path.is_file()}

    def test_a_second_run_changes_nothing(self):
        self.setup_demo()
        first = self.files()
        self.assertEqual(sorted(first), ["briefs/demo-triage.md", "demo-settings.json", "demo-tracker.md", "timers.md"])
        self.assertIn("#examplefly-feedback (C0EXAMPLE02) | none", first["demo-tracker.md"])
        self.assertIn("| demo-triage | 12 9-17 * * 1-5 | yes | routines | Examplefly triage: do ~/briefs/demo-triage.md now. |",
                      first["timers.md"])
        self.assertNotIn("{{", "".join(first.values()))
        self.setup_demo()
        self.assertEqual(self.files(), first)

    def test_live_data_stays(self):
        (self.home / "briefs").mkdir(parents=True)
        (self.home / "demo-tracker.md").write_text("member data\n")
        (self.home / "briefs/demo-triage.md").write_text("by hand\n")
        (self.home / "timers.md").write_text(
            f"# Timers\n\n{HEAD}\n|---|---|---|---|---|\n| a | 1 * * * * | yes | x | keep |\n| demo-triage | 5 5 * * * | yes | old | old |\n\nnotes\n")
        self.setup_demo()
        after = self.files()
        self.assertEqual(after["demo-tracker.md"], "member data\n")
        self.assertEqual(after["briefs/demo-triage.md.before-setup"], "by hand\n")
        self.assertIn("| a | 1 * * * * | yes | x | keep |\n| demo-triage | 12 9-17", after["timers.md"])
        self.assertTrue(after["timers.md"].endswith("\n\nnotes\n"))
        self.assertEqual(after["timers.md"].count("demo-triage |"), 1)

    def test_changed_settings_reach_the_timer(self):
        self.setup_demo()
        path = self.home / "demo-settings.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "schedule": "1 2 * * *"}))
        self.setup_demo()
        self.assertIn("| demo-triage | 1 2 * * * |", (self.home / "timers.md").read_text())
        self.assertIn("1 2 * * *", path.read_text())

    def test_two_names_share_a_folder(self):
        self.setup_demo()
        self.flow("setup", "--home", str(self.home))
        text = (self.home / "timers.md").read_text()
        self.assertIn("| demo-triage |", text)
        self.assertIn("| support-triage |", text)

    def test_a_schedule_that_stops_the_timers_writes_nothing(self):
        demo = json.loads((SKILL / "dry-run/settings.json").read_text())
        file = self.home.parent / "schedule.json"
        for when in ("*/30 9-17 * * *", "0,30 * * * *", "41 8 * * mon", "61 8 * * *", "1 17-9 * * *", "1 24 * * *", "1 2 3 * *", "1 2 * *"):
            with self.subTest(when):
                file.write_text(json.dumps({**demo, "schedule": when}))
                self.assertIn("schedule", self.flow("setup", "--home", str(self.home), "--settings", str(file), code=2))
                self.assertFalse(self.home.exists())

    def test_wrong_settings_write_nothing(self):
        wrong = Path(self.home.parent) / "wrong.json"
        wrong.write_text('{"product": "X", "channels": [{"id": "general"}]}')
        out = self.flow("setup", "--home", str(self.home), "--settings", str(wrong), code=2)
        self.assertIn("channels", out)
        self.assertFalse(self.home.exists())


if __name__ == "__main__":
    unittest.main()
