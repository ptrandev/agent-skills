"""no-icloud: a real sandbox on a Mac, in a temporary home folder with a folder of the same name as iCloud Drive."""

import json
import subprocess
import sys
import unittest

from scratch import T3, ScratchHome

NO_ICLOUD = T3 / "bin/no-icloud"
LINK_SKILLS = T3.parent / "scripts/link-skills"
CLOUD = "Library/Mobile Documents"


class NoICloud(ScratchHome):
    def setUp(self):
        super().setUp()
        for folder in (CLOUD, "Desktop", "Documents", "Downloads"):
            (self.home / folder).mkdir(parents=True)
            (self.home / folder / "file").write_text("text\n")
        (self.home / "link").symlink_to(self.home / CLOUD)

    def call(self, *args):
        return subprocess.run([NO_ICLOUD, *args], env=self.env, cwd=self.home, capture_output=True, text=True)

    def test_arguments_exit_code_and_shell_line(self):
        self.assertEqual(self.call("printf", "%s|", "a b", "$HOME").stdout, "a b|$HOME|")
        self.assertEqual(self.call("printf '%s|' 'a b' \"$HOME\"").stdout, f"a b|{self.home}|")
        self.assertEqual(self.call("sh", "-c", "exit 7").returncode, 7)
        self.assertEqual(self.call("exit 5").returncode, 5)
        self.assertEqual(self.call().returncode, 2)

    @unittest.skipUnless(sys.platform == "darwin", "iCloud Drive exists only on a Mac")
    def test_the_folders_of_icloud_are_closed_and_the_others_stay_open(self):
        for command in (["ls", CLOUD], ["ls", "link/"], ["cat", "link/file"], ["find", CLOUD], ["ls", "Desktop"],
                        ["cat", "Documents/file"], ["touch", f"{CLOUD}/new"], [NO_ICLOUD, "ls", CLOUD],
                        ["python3", "-c", f"import os; os.listdir('{CLOUD}')"]):
            result = self.call(*command)
            self.assertNotEqual(result.returncode, 0, command)
            self.assertIn("Operation not permitted", result.stderr, command)
        self.assertEqual(self.call("cat", "Downloads/file").stdout, "text\n")
        self.assertEqual(self.call("touch new && ls new").stdout, "new\n")

    @unittest.skipUnless(sys.platform == "darwin", "macOS limits these programs only inside a sandbox")
    def test_programs_that_fail_in_a_sandbox_still_work(self):
        self.assertIn("launchd", self.call("ps", "-p", "1", "-o", "comm=").stdout)
        self.assertGreater(len(self.call("launchctl", "list").stdout.splitlines()), 1)
        self.assertNotIn("sandboxed", self.call("/usr/bin/log show --last 1s 2>&1").stdout)
        self.assertEqual(self.call("sandbox-exec", "-p", "(version 1)(allow default)", "/bin/echo", "ok").stdout, "ok\n")

    @unittest.skipUnless(sys.platform == "darwin", "link-skills sets this block only on a Mac")
    def test_link_skills_writes_the_block_and_keeps_other_rules(self):
        self.write(self.home / ".config/herdr-core/local.env", "")
        settings = self.home / ".claude/settings.json"
        self.write(settings, json.dumps({"env": {"MINE": "1"}, "permissions": {"deny": ["Read(~/mine)"]}}))
        for _ in range(2):
            subprocess.run([LINK_SKILLS, "--scope", "user", "--host", "claude"], env=self.env, check=True, capture_output=True)
        result = json.loads(settings.read_text())
        copy = self.home / ".local/bin/no-icloud"
        self.assertEqual(result["env"], {"MINE": "1", "CLAUDE_CODE_SHELL_PREFIX": str(copy)})
        self.assertEqual(result["permissions"]["deny"], [
            "Read(~/mine)", "Read(~/Library/Mobile Documents/**)", "Read(~/Desktop/**)", "Read(~/Documents/**)"])
        self.assertEqual(copy.read_bytes(), NO_ICLOUD.read_bytes())
        self.assertTrue(copy.stat().st_mode & 0o100)


if __name__ == "__main__":
    unittest.main()
