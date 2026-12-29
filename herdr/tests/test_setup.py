"""Set up an empty home folder, check it, and move the private parts to it."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERDR = Path(__file__).resolve().parents[1]
REPO = HERDR.parent
sys.path.insert(0, str(HERDR / "lib"))
import doctor  # noqa: E402


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.homes = tempfile.TemporaryDirectory(prefix="hs-")
        self.addCleanup(self.homes.cleanup)
        self.home = self.new_home("new")

    def new_home(self, name):
        home = Path(self.homes.name).resolve() / name
        (home / "Git").mkdir(parents=True)
        return home

    def call(self, *command, home=None, exit_code=0, **options):
        home = home or self.home
        env = {key: value for key, value in os.environ.items() if not key.startswith(("HERDR_", "HC_", "XDG_", "CLAUDE"))}
        # Without a runtime folder, systemctl --user cannot reach the live services of this machine.
        env.update(HOME=str(home), PATH=f"{home}/.local/bin:{env['PATH']}", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")
        result = subprocess.run(command, env=env, cwd=home, capture_output=True, timeout=60, **options)
        self.assertEqual(result.returncode, exit_code, result.stderr)
        return result.stdout

    def install(self, role="desktop", home=None):
        self.call(str(HERDR / "install"), role, home=home)

    def states(self, group):
        report = json.loads(self.call("herdr-doctor", "--json"))["report"]
        return [fact for state, fact in report[group] if state != "ok"]

    def test_install_twice_gives_a_clean_check(self):
        for role in ("laptop", "desktop"):
            with self.subTest(role=role):
                self.home = self.new_home(role)
                self.install(role)
                before = {path: path.read_bytes() for path in self.home.rglob("*.json") if path.is_file()}
                self.install(role)
                self.assertEqual(before, {path: path.read_bytes() for path in before})
                self.assertEqual(self.states("Links"), [])
                self.assertEqual(self.states("Settings"), [])
                self.assertIn("HERDR_PEER in", " ".join(self.states("Machine")))
                self.assertIn(f"HERDR_ROLE={role}", (self.home / ".config/herdr-core/local.env").read_text())
                with (self.home / ".config/herdr-core/local.env").open("a") as env:
                    env.write("HERDR_BACKUP_REPO=owner/name\n")
                self.assertEqual("no backup yet" in " ".join(self.states("Private parts")), role == "desktop")

    def test_install_keeps_own_settings_and_files(self):
        (self.home / ".claude").mkdir()
        (self.home / ".codex").mkdir()
        settings = self.home / ".claude/settings.json"
        settings.write_text(json.dumps({"model": "old", "autoCompactWindow": 5, "skillOverrides": {"mine": "on", "stale": "off"}}))
        codex = self.home / ".codex/config.toml"
        codex.write_text('model = "old"\nnotify = ["x"]\n\n[projects."/a"]\nmodel = "table value"\ntrust_level = "trusted"\n')
        (self.home / ".claude/CLAUDE.md").write_text("my own rules\n")
        self.install()

        merged = json.loads(settings.read_text())
        shared = json.loads((REPO / "global/claude-settings.json").read_text())
        self.assertEqual({key: merged[key] for key in shared}, shared)
        self.assertEqual(merged["autoCompactWindow"], 5)
        self.assertEqual(merged["skillOverrides"]["mine"], "on")
        self.assertNotIn("stale", merged["skillOverrides"])
        self.assertEqual(merged["skillOverrides"]["merge-master"], "off")
        text = codex.read_text()
        self.assertIn('model = "gpt-6.2-sol"\nnotify = ["x"]\n', text)
        self.assertIn('[projects."/a"]\nmodel = "table value"\ntrust_level = "trusted"\n', text)
        self.assertLess(text.index("service_tier"), text.index("[projects"))
        self.assertEqual((self.home / ".claude/CLAUDE.md").read_text(), "my own rules\n")
        self.assertTrue(any("CLAUDE.md" in fact for fact in self.states("Links")))

    def test_linker_leaves_settings_alone_without_herdr(self):
        (self.home / ".claude").mkdir()
        self.call(str(REPO / "scripts/link-skills"), "--scope", "user")
        self.assertTrue((self.home / ".claude/skills/phillip").is_symlink())
        self.assertFalse((self.home / ".claude/settings.json").exists())
        self.assertFalse((self.home / ".codex/config.toml").exists())

    def test_private_parts_move_to_the_new_home(self):
        old, new = self.new_home("old"), self.home
        for home in (old, new):
            self.install(home=home)
            self.call("git", "init", "-q", "Git/shop", home=home)
            (home / "Git/shop/.gitignore").write_text(".env\n")
        slug = str(old).replace("/", "-").replace(".", "-") + "--herdr-orchestrator"
        memory = old / f".claude-work/projects/{slug}/memory"
        # The personal profile reads the same memory.
        (old / f".claude/projects/{slug}/memory/MEMORY.md").write_text("remember\n")
        self.assertEqual((memory / "MEMORY.md").read_text(), "remember\n")
        (old / ".herdr/orchestrator/ledger.md").write_text("ledger\n")
        (old / ".herdr/orchestrator/briefs/a.md").write_text("brief\n")
        (old / "Git/shop/.env").write_text("KEY=secret-value\n")
        (old / "Git/shop/.env.example").write_text("KEY=\n")
        (old / ".token").write_text("token\n")
        (old / ".config/herdr-core/private-paths").write_text(".token\n")
        # One file is newer in the new home, and one is older there.
        (new / ".herdr/orchestrator/ledger.md").write_text("newer ledger\n")
        os.utime(new / ".herdr/orchestrator/ledger.md", (2e9, 2e9))
        (new / ".herdr/orchestrator/briefs/a.md").write_text("older brief\n")
        os.utime(new / ".herdr/orchestrator/briefs/a.md", (1e9, 1e9))

        open_parts = self.call("herdr-private", "pack", "--no-secrets", "-", home=old)
        archive = self.call("herdr-private", "pack", "-", home=old)
        listed = subprocess.run(["tar", "tz"], input=open_parts, capture_output=True, check=True).stdout.decode()
        self.assertNotIn(".env", listed)
        self.assertNotIn(".token", listed)

        self.assertIn(b"would write", self.call("herdr-private", "unpack", "--dry-run", "-", input=archive))
        self.assertFalse((new / ".token").exists())
        self.call("herdr-private", "unpack", "-", input=archive)
        new_memory = new / f".claude-work/projects/{str(new).replace('/', '-').replace('.', '-')}--herdr-orchestrator/memory"
        self.assertEqual((new_memory / "MEMORY.md").read_text(), "remember\n")
        self.assertEqual((new / ".herdr/orchestrator/ledger.md").read_text(), "newer ledger\n")
        self.assertEqual((new / ".herdr/orchestrator/briefs/a.md").read_text(), "brief\n")
        [saved] = (new / ".herdr/replaced").rglob("a.md")
        self.assertEqual(saved.read_text(), "older brief\n")
        self.assertEqual((new / "Git/shop/.env").read_text(), "KEY=secret-value\n")
        self.assertEqual((new / "Git/shop/.env").stat().st_mode & 0o777, 0o600)
        self.assertFalse((new / "Git/shop/.env.example").exists())
        self.assertEqual((new / ".token").read_text(), "token\n")
        self.assertIn(b"0 new, ", self.call("herdr-private", "unpack", "-", input=archive))

    def test_unpack_refuses_a_path_outside(self):
        self.install()
        (self.home / "evil").write_text("x")
        archive = self.call("tar", "czPf", "-", "--transform", "s,^,memory/../../," , "evil") if shutil.which("apt") else None
        if archive:
            self.call("herdr-private", "unpack", "-", input=archive, exit_code=1)


class TimersFileTest(unittest.TestCase):
    HEAD = "| name | when | repeat | to | prompt |\n|---|---|---|---|---|\n"

    def test_documented_example_is_valid(self):
        text = (REPO / "skills/orchestrator/references/timers.md").read_text()
        self.assertEqual(doctor.timer_problems(text.split("```")[1]), [])

    def test_wrong_rows(self):
        for row, problem in {
            "| a | 2026-12-31 | no | routines | go |": "YYYY-MM-DD",
            "| a | 5 4 * * | yes | routines | go |": "5 cron",
            "| a | 5 4 * * * | daily | routines | go |": "yes or no",
            "| a | 5 4 * * * | yes | go |": "5 cells",
            "- daily 10:23: check": "5 cells",
        }.items():
            with self.subTest(row=row):
                [found] = doctor.timer_problems(self.HEAD + row)
                self.assertIn(problem, found)
        self.assertIn("twice", doctor.timer_problems(self.HEAD + "| a | 5 4 * * * | yes | routines | go |\n" * 2)[0])
        self.assertIn("header", doctor.timer_problems("- daily 10:23: check")[0])


if __name__ == "__main__":
    unittest.main()
