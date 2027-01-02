"""agent-fence, codex-laptop, and the fence in t3-hc: a real sandbox on a Mac, in a temporary home folder."""

import json
import subprocess
import sys
import unittest

from scratch import T3, ScratchHome

FENCE = T3 / "bin/agent-fence"
LINK_SKILLS = T3.parent / "scripts/link-skills"
CLOUD = "Library/Mobile Documents"
CLOSED = (CLOUD, "Library/CloudStorage/Drive", "Library/Containers/com.apple.Notes", "Desktop", "Documents", "Movies", "A new folder (1)")
OPEN = ("Downloads", "Git/repo", ".herdr", "Library/Caches", "Library/Containers/com.docker.docker")
mac = unittest.skipUnless(sys.platform == "darwin", "the fence exists only on a Mac")


class Fence(ScratchHome):
    def setUp(self):
        super().setUp()
        for folder in (*CLOSED, *OPEN):
            (self.home / folder).mkdir(parents=True, exist_ok=True)
            (self.home / folder / "file").write_text("text\n")
        (self.home / "link").symlink_to(self.home / CLOUD)
        self.bin = self.home / ".local/bin"
        self.write(self.bin / "agent-fence", FENCE.read_text(), 0o755)

    def call(self, *args):
        return subprocess.run([FENCE, *args], env=self.env, cwd=self.home, capture_output=True, text=True)

    def test_arguments_exit_code_and_shell_line(self):
        self.assertEqual(self.call("printf", "%s|", "a b", "$HOME").stdout, "a b|$HOME|")
        self.assertEqual(self.call("printf '%s|' 'a b' \"$HOME\"").stdout, f"a b|{self.home}|")
        self.assertEqual(self.call("sh", "-c", "exit 7").returncode, 7)
        self.assertEqual(self.call("exit 5").returncode, 5)
        self.assertEqual(self.call().returncode, 2)

    @mac
    def test_closed_and_open_folders(self):
        commands = [["ls", "link/"], ["cat", "link/file"], ["touch", "Movies/new"], ["ls", "/Volumes"], [FENCE, "ls", "Movies"],
                    ["python3", "-c", "import os; os.listdir('Desktop')"], ["find", "Movies"]]
        for command in [*commands, *(["ls", folder] for folder in CLOSED), *(["cat", f"{folder}/file"] for folder in CLOSED)]:
            result = self.call(*command)
            self.assertNotEqual(result.returncode, 0, command)
            self.assertIn("Operation not permitted", result.stderr, command)
        for folder in OPEN:
            self.assertEqual(self.call("cat", f"{folder}/file").stdout, "text\n", folder)
        self.assertEqual(self.call("touch new && ls -l . >/dev/null && ls new").stdout, "new\n")

    @mac
    def test_programs_that_fail_in_a_sandbox_still_work(self):
        self.assertIn("launchd", self.call("ps", "-p", "1", "-o", "comm=").stdout)
        self.assertGreater(len(self.call("launchctl", "list").stdout.splitlines()), 1)
        self.assertNotIn("sandboxed", self.call("/usr/bin/log show --last 1s 2>&1").stdout)
        self.assertEqual(self.call("sandbox-exec", "-p", "(version 1)(allow default)", "/bin/echo", "ok").stdout, "ok\n")

    @mac
    def test_link_skills_writes_the_rules_and_keeps_others(self):
        self.write(self.home / ".config/herdr-core/local.env", "")
        settings = self.home / ".claude/settings.json"
        self.write(settings, json.dumps({"env": {"MINE": "1"}, "permissions": {"deny": ["Read(~/mine)"]}}))
        for _ in range(2):
            subprocess.run([LINK_SKILLS, "--scope", "user", "--host", "claude"], env=self.env, check=True, capture_output=True)
        result = json.loads(settings.read_text())
        self.assertEqual(result["env"], {"MINE": "1", "CLAUDE_CODE_SHELL_PREFIX": str(self.bin / "agent-fence")})
        deny = result["permissions"]["deny"]
        self.assertEqual(len(deny), len(set(deny)))
        for rule in ("Read(~/mine)", f"Read(~/{CLOUD}/**)", "Edit(~/Desktop/**)", "Read(~/A new folder (1)/**)", "Read(//Volumes/**)"):
            self.assertIn(rule, deny)
        self.assertNotIn("Downloads", str(deny))

    @mac
    def test_hc_starts_programs_in_the_fence(self):
        self.write(self.bin / "herdr-core", "#!/bin/sh\nprintf '%s|' \"$@\"\n", 0o755)
        (self.bin / "hc").symlink_to("herdr-core")
        self.run_script(self.write(self.bin / "t3-hc", (T3 / "bin/t3-hc").read_text(), 0o755), "on")
        fence = str(self.bin / "agent-fence")
        for args, expected in (
            (["run", "--bg", "--name", "x", "--", "ls", "-la"], ["run", "--bg", "--name", "x", "--", fence, "ls", "-la"]),
            (["exec", "--timeout", "5", "ls", "--on", "x"], ["exec", "--timeout", "5", fence, "ls", "--on", "x"]),
            (["run", "ls | wc -l"], ["run", fence, "ls | wc -l"]),
            (["exec", "--on", "desktop", "ls"], ["exec", "--on", "desktop", "ls"]),
            (["run", "no-such-template", "a task"], ["run", "no-such-template", "a task"]),
            (["run", "--bg"], ["run", "--bg"]),
            (["run", "--bg", "codex", "a task"], ["run", "--bg", "codex", "a task"]),
            (["file", "read", f"{self.home}/Downloads/file"], ["file", "read", f"{self.home}/Downloads/file"]),
        ):
            self.assertEqual(self.run_script(self.bin / "hc", *args).stdout, "|".join(expected) + "|")
        self.run_script(self.bin / "hc", "file", "read", f"{self.home}/Movies/file", exit_code=1)

    @mac
    def test_codex_gets_the_closed_folders_in_its_own_sandbox(self):
        self.write(self.home / ".local/share/codex-cli/bin/codex", "#!/bin/sh\necho \"$CODEX_HOME\"\nprintf '%s\\n' \"$@\"\n", 0o755)
        codex = self.write(self.bin / "codex", (T3 / "bin/codex-laptop").read_text(), 0o755)
        for args, base in ((["exec", "-s", "read-only", "hi"], ":read-only"), (["exec", "hi"], ":read-only"), (["-m", "x", "review"], ":read-only"),
                           (["--sandbox=workspace-write", "hi"], ":workspace"), (["resume", "--last"], ":workspace"), ([], ":workspace")):
            home, flag, default, _, profile, *rest = self.run_script(codex, *args).stdout.splitlines()
            self.assertEqual((home, flag, default), (str(self.home / ".codex-work"), "-c", 'default_permissions="closed"'))
            self.assertIn(f'extends="{base}"', profile)
            self.assertIn(f'"{self.home}/{CLOUD}"="deny"', profile)
            self.assertEqual(rest, [arg for arg in args if arg not in ("-s", "read-only", "--sandbox=workspace-write")])
        for args in (["app-server"], ["exec", "--dangerously-bypass-approvals-and-sandbox", "hi"], ["login"]):
            self.assertEqual(self.run_script(codex, *args).stdout.splitlines()[1:], args)


if __name__ == "__main__":
    unittest.main()
