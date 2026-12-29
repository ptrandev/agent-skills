"""The Claude logins: their folders, and the login that a worker gets."""

import json
import re
import shutil
import subprocess

from scratch import BIN, ORCHESTRATOR, TASK, ScratchSession

PROFILES = BIN.parent / "lib/profiles.py"


class Profiles(ScratchSession):
    def prepare(self):
        return self.call("python3", str(PROFILES), "prepare")

    def test_folders_get_everything_but_the_login(self):
        work = self.home / ".claude-work"
        (self.home / ".claude/skills").mkdir(parents=True)
        memory = work / "projects/-repo/memory"
        memory.mkdir(parents=True)
        (memory / "MEMORY.md").write_text("work fact")
        (work / "agents").mkdir()
        (work / ".credentials.json").write_text("secret-login")
        (work / "settings.json").write_text(json.dumps({
            "theme": "dark", "env": {"KEY": "work"}, "hooks": {}, "enabledPlugins": {"a": True},
            "permissions": {"defaultMode": "bypassPermissions", "allow": ["Bash(work)"]}}))
        (work / ".claude.json").write_text(json.dumps({
            "hasCompletedOnboarding": True, "oauthAccount": {"id": "ultra-account"}, "userID": "ultra-user",
            "mcpServers": {"work": {}}, "projects": {str(self.worktree): {"hasTrustDialogAccepted": True}}}))
        team, personal = self.home / ".claude-team", self.home / ".claude-personal"
        team.mkdir()
        (team / ".claude.json").write_text(json.dumps({"oauthAccount": {"id": "team-account"}}))

        self.prepare()
        self.assertEqual(self.prepare(), "")

        for folder in (team, personal):
            self.assertTrue((folder / "CLAUDE.md").samefile(BIN.parents[1] / "global/CLAUDE.md"))
            self.assertTrue((folder / "skills").samefile(self.home / ".claude/skills"))
            self.assertFalse((folder / ".credentials.json").exists())
            self.assertNotIn("ultra-", (folder / ".claude.json").read_text())
            self.assertTrue(json.loads((folder / ".claude.json").read_text())["hasCompletedOnboarding"])
        state = json.loads((team / ".claude.json").read_text())
        self.assertEqual(state["oauthAccount"], {"id": "team-account"})
        self.assertTrue(state["projects"][str(self.worktree)]["hasTrustDialogAccepted"])
        self.assertEqual((team / "projects/-repo/memory/MEMORY.md").read_text(), "work fact")
        self.assertTrue((team / "agents").exists())
        self.assertEqual(json.loads((personal / "settings.json").read_text()),
                         {"theme": "dark", "permissions": {"defaultMode": "bypassPermissions"}})
        self.assertFalse((personal / "projects").exists())
        self.assertFalse((personal / "agents").exists())
        self.assertNotIn("mcpServers", json.loads((personal / ".claude.json").read_text()))

    def test_login_of_a_worker(self):
        self.start_orchestrator()
        for name, options, folder, label in (
            ("default", (), ".claude-work", "ultra"), ("old", ("--profile", "work"), ".claude-work", "ultra"),
            ("team", ("--profile", "team"), ".claude-team", "team"),
            ("private", ("--profile", "personal"), ".claude-personal", "personal"),
        ):
            with self.subTest(name):
                worker = self.start_worker(name, ORCHESTRATOR, *options)
                self.assertEqual(self.starts(worker)[-1]["profile"], str(self.home / folder))
                self.assertEqual(worker["labels"]["herdr.profile"], label)
        project = re.sub(r"[^a-zA-Z0-9-]", "-", str(self.worktree))
        shared = self.home / f".claude-work/projects/{project}/memory"
        self.assertTrue((self.home / f".claude-team/projects/{project}/memory").samefile(shared))
        self.assertFalse((self.home / f".claude-personal/projects/{project}/memory").exists())

        self.config.write_text(self.config.read_text().replace("PROFILE=ultra", "PROFILE=team"))
        self.assertEqual(self.start_worker("set", ORCHESTRATOR)["labels"]["herdr.profile"], "team")

    def usage(self, profile, week, session):
        text = (f"Current session: {session}% used · 6m of 5h · resets 11:50pm (UTC)\n"
                f"Current week (all models): {week}% used · day 2 of 7 · resets 11:59pm (UTC)\n")
        event = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        (self.home / f"usage.claude-{profile}.jsonl").write_text(json.dumps(event) + "\n")

    def pick(self, expected, code=0):
        shutil.rmtree(self.home / ".cache", ignore_errors=True)
        self.assertEqual(self.call(str(BIN / "herdr-claude-usage"), "--pick", exit_code=code).strip(), expected)

    def test_auto_uses_team_first_then_ultra(self):
        self.pick("team")  # No limit can be read.
        self.usage("work", 10, 10)
        for week, session, expected in ((94, 89, "team"), (95, 0, "ultra"), (0, 90, "ultra")):
            with self.subTest((week, session)):
                self.usage("team", week, session)
                self.pick(expected)
        self.usage("team", 0, 0)
        self.assertEqual(self.call(str(BIN / "herdr-claude-usage"), "--pick").strip(), "ultra")  # From the cache.

        self.start_orchestrator()
        self.config.write_text(self.config.read_text().replace("PROFILE=ultra", "PROFILE=auto"))
        shutil.rmtree(self.home / ".cache")
        self.assertEqual(self.start_worker("first", ORCHESTRATOR)["labels"]["herdr.profile"], "team")
        self.usage("team", 96, 0)
        shutil.rmtree(self.home / ".cache")
        self.assertEqual(self.start_worker("second", ORCHESTRATOR)["labels"]["herdr.profile"], "ultra")
        self.assertEqual(self.get("first")["labels"]["herdr.profile"], "team")
        self.usage("work", 90, 0)
        self.pick("", code=3)
        (self.home / "codex-used").write_text("95")
        self.call(str(BIN / "herdr-worker"), "--name", "third", "--cwd", str(self.worktree), "--on", "local",
                  "--parent", ORCHESTRATOR, TASK, exit_code=1)

        # Without a team login, auto uses ultra.
        self.usage("team", 0, 0)
        shutil.rmtree(self.home / ".cache")
        (self.home / ".claude-team/signed-out").touch()
        self.assertEqual(self.start_worker("fourth", ORCHESTRATOR)["labels"]["herdr.profile"], "ultra")

    def test_missing_login_and_wrong_names_stop_the_start(self):
        self.start_orchestrator()
        (self.home / ".claude-team").mkdir()
        (self.home / ".claude-team/signed-out").touch()
        for options, message in (
            (("--profile", "team"), "CLAUDE_CONFIG_DIR=~/.claude-team claude, then /login"),
            (("--profile", "other"), "--profile must be auto, ultra, team, or personal"),
            (("--profile", "personal", "--agent", "codex"), "only a work login"),
        ):
            with self.subTest(options):
                result = subprocess.run(
                    [str(BIN / "herdr-worker"), "--name", "w", "--cwd", str(self.worktree), "--on", "local",
                     "--parent", ORCHESTRATOR, *options, TASK],
                    env=self.env, cwd=self.home, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
