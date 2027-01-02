"""t3/install: the settings of T3 Code, the rules, and the scripts."""

import json
import plistlib
from pathlib import Path

from scratch import T3, ScratchHome


class Install(ScratchHome):
    def setUp(self):
        super().setUp()
        self.path = self.home / ".t3/userdata/settings.json"
        self.backup = self.path.with_name("settings.json.before-herdr-setup")

    def install(self, role="desktop"):
        return self.run_script(T3 / "install", role).stdout

    def settings(self):
        return json.loads(self.path.read_text())

    def test_first_install_without_a_settings_file(self):
        self.install()
        settings = self.settings()
        self.assertEqual(settings["environmentName"], "Desktop")
        self.assertEqual(settings["defaultModelSelection"]["instanceId"], "claude_team")
        self.assertEqual(settings["fallbackModelSelection"]["instanceId"], "claudeAgent")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.backup.exists())
        self.assertFalse((self.home / ".local/bin/codex").exists())  # Only the laptop gets codex-laptop.
        for source in (T3 / "bin").iterdir():
            if source.name == "codex-laptop":
                continue
            script = self.home / ".local/bin" / source.name
            self.assertEqual(script.read_bytes(), source.read_bytes())
            self.assertTrue(script.stat().st_mode & 0o100)
        for source in ("cleanup.md", "routines.md", "lib/threads.py", "lib/logins.py", "lib/inbox.py"):
            self.assertEqual((self.home / ".t3/setup" / source.split("/")[-1]).read_bytes(), (T3 / source).read_bytes())
        for agent in (".claude", ".agents"):
            skill = self.home / ".herdr/orchestrator" / agent / "skills/t3-orchestrator/SKILL.md"
            self.assertEqual(skill.read_text(), (T3 / "orchestrator-skill.md").read_text())

    def test_the_hook_of_the_inbox(self):
        path = self.home / ".herdr/orchestrator/.claude/settings.json"
        mine = {"hooks": [{"type": "command", "command": "true"}]}
        self.write(path, json.dumps({"permissions": {"allow": ["x"]}, "hooks": {"SessionEnd": [mine], "UserPromptSubmit": [mine]}}))
        self.install()
        once = path.read_text()
        self.install()
        self.assertEqual(path.read_text(), once)
        settings = json.loads(once)
        self.assertEqual((settings["permissions"], settings["hooks"]["SessionEnd"]), ({"allow": ["x"]}, [mine]))
        first, ours = settings["hooks"]["UserPromptSubmit"]
        self.assertEqual(first, mine)
        # A script that is missing or fails must not stop a message, because exit code 2 does that.
        script = self.home / ".local/bin/t3-inbox"
        script.write_text("#!/bin/sh\nexit 2\n")
        self.run_script("sh", "-c", ours["hooks"][0]["command"])
        script.unlink()
        self.run_script("sh", "-c", ours["hooks"][0]["command"])

    def test_systemd_units_only_on_the_desktop(self):
        units = self.home / ".config/systemd/user"
        self.install("laptop")
        self.assertFalse(units.exists())
        self.install("desktop")
        self.assertEqual({unit.name: unit.read_bytes() for unit in units.iterdir()},
                         {unit.name: unit.read_bytes() for unit in (T3 / "systemd").iterdir()})

    def test_launch_agents_only_on_the_laptop(self):
        agents = self.home / "Library/LaunchAgents"
        self.install("desktop")
        self.assertFalse(agents.exists())
        self.stub("launchctl", f"touch {self.home}/touched")
        self.install("laptop")
        self.assertEqual((self.home / ".local/bin/codex").read_bytes(), (T3 / "bin/codex-laptop").read_bytes())
        self.assertEqual({path.name for path in agents.iterdir()}, {path.name for path in (T3 / "launchd").iterdir()})
        for path in agents.iterdir():
            job = plistlib.loads(path.read_bytes())
            self.assertEqual(job["Label"], path.stem)
            self.assertTrue(Path(job["ProgramArguments"][0]).is_file(), job["ProgramArguments"])
            self.assertNotIn("@HOME@", path.read_text())
        self.assertFalse((self.home / "touched").exists())  # The jobs of the real login stay as they are.

    def test_unknown_settings_stay_and_the_old_file_is_kept(self):
        old = json.dumps({
            "theme": "mine", "environmentName": "old",
            "providerInstances": {"other": {"driver": "x"},
                                  "claude_team": {"accent": "red", "config": {"homePath": "/old", "extra": 1}}},
            "defaultProjectScripts": [{"id": "own", "command": "true"}, {"id": "herdr-setup", "command": "old"}],
        })
        self.write(self.path, old)
        self.install()
        settings = self.settings()
        self.assertEqual(self.backup.read_text(), old)
        self.assertEqual(settings["theme"], "mine")
        self.assertEqual(settings["environmentName"], "Desktop")
        self.assertEqual(settings["providerInstances"]["other"], {"driver": "x"})
        team = settings["providerInstances"]["claude_team"]
        self.assertEqual((team["accent"], team["config"]["extra"]), ("red", 1))
        self.assertEqual(team["config"]["homePath"], str(self.home / ".claude-team"))
        scripts = {script["id"]: script["command"] for script in settings["defaultProjectScripts"]}
        self.assertEqual(scripts, {"own": "true", "herdr-setup": str(self.home / ".local/bin/t3-worktree-setup")})

    def test_a_later_change_keeps_the_original_copy(self):
        self.write(self.path, '{"theme": "mine"}')
        self.install()
        self.install("laptop")
        self.assertEqual(self.settings()["environmentName"], "Laptop")
        self.assertEqual(self.backup.read_text(), '{"theme": "mine"}')

    def test_second_run_changes_nothing(self):
        self.write(self.home / ".config/herdr-core/local.env", 'HERDR_BROWSER="Desk"\n')
        self.write(self.path, '{"theme": "mine"}')
        self.install()
        before = {path: path.read_bytes() for path in self.home.rglob("*") if path.is_file()}
        self.assertEqual(self.install(), "settings: no change\n")
        self.assertEqual({path: path.read_bytes() for path in self.home.rglob("*") if path.is_file()}, before)

    def test_codex_home(self):
        def codex_home():
            return self.settings()["providerInstances"]["codex"]["config"]["homePath"]
        self.install("laptop")
        self.assertEqual(codex_home(), str(self.home / ".codex"))
        (self.home / ".codex-work").mkdir()
        self.install("laptop")
        self.assertEqual(codex_home(), str(self.home / ".codex-work"))
        self.assertEqual(self.settings()["environmentName"], "Laptop")

    def test_browser_line(self):
        rules = self.home / ".t3/setup/session.md"
        self.install()
        self.assertEqual(rules.read_text(), (T3 / "session.md").read_text())
        self.write(self.home / ".config/herdr-core/local.env", 'HERDR_BROWSER="Desk Chrome"\n')
        self.install()
        self.assertEqual(rules.read_text().count('the one named "Desk Chrome"'), 1)

    def test_chrome_only_on_ultra(self):
        self.install()
        instances = self.settings()["providerInstances"]
        self.assertEqual([name for name, instance in instances.items() if "--chrome" in json.dumps(instance)],
                         ["claudeAgent"])
        self.assertEqual(instances["claudeAgent"]["config"]["homePath"], str(self.home / ".claude-work"))
        for name in ("claudeAgent", "claude_team"):
            self.assertIn(f"--append-system-prompt-file {self.home}/.t3/setup/session.md",
                          instances[name]["config"]["launchArgs"])

    def test_wrong_role_writes_nothing(self):
        self.run_script(T3 / "install", "phone", exit_code=1)
        self.assertFalse((self.home / ".t3/userdata").exists())
