"""The backup of the private parts: masks, the check before a push, failures in a row, and the restore."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERDR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERDR / "lib"))
import backup  # noqa: E402
import doctor  # noqa: E402

# Built from parts, so that a scanner finds no secret in this file.
FAKE_TOKEN = "ghp_" + "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC1dF3hJ5"
FAKE_KEY = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"

# Stands in for gh. It answers the visibility from a file. Stands in for hc: it records the message.
GH = '#!/bin/sh\ncat "$HOME/visibility"\n'
HC = '#!/bin/sh\nprintf "%s\\n" "$*" >>"$HOME/messages"\n'


class MaskTest(unittest.TestCase):
    def test_masks(self):
        for text, masked in {
            "call 404-822-7763 now": "call [phone] now",
            "(+14048227763)": "([phone])",
            "(404) 822-7763, 404.822.7763, 1 404 822 7763": "[phone], [phone], [phone]",
            "phone 4048227763": "phone [phone]",
            "+44 20 7946 0958": "[phone]",
            "the phone ends with 7824": "the phone ends with [phone]",
            "a.b+c@mail.example.com wrote": "[email] wrote",
            "ssh me@10.1.2.3 and 203.0.113.0/24": "ssh me@[ip] and [ip]/24",
            "ubuntu@ip-10-1-2-3 key": "ubuntu@[ip] key",
            "(code 123456)": "(code [code])",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(backup.mask(text), masked)
                self.assertEqual(backup.mask(masked), masked)

    def test_leaves_other_numbers(self):
        for text in ("http://127.0.0.1:31311/app", "ts 1798414713.365509", "PR comment 8124621326", "run 52290186032",
                     "2026-12-28T04:28:15Z", "4,728 M tokens", "id 70b970d6-8eb6-4384-8d23-3e05fa09c5f3", "version 1.4.16"):
            with self.subTest(text=text):
                self.assertEqual(backup.mask(text), text)


class BackupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hb-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        self.home = self.new_home("old")
        self.write(".herdr/orchestrator/ledger.md", "# Ledger\nAnna called from 404-822-7763\n\n## Log\n")
        self.write(".herdr/orchestrator/timers.md", "| name | when | repeat | to | prompt |\n|---|---|---|---|---|\n| a | 5 4 * * * | yes | routines | go |\n")
        self.write(".herdr/orchestrator/briefs/a.md", "brief\n")
        self.write(".herdr/reports/a.md", "a report\n")
        self.write(self.memory(self.home), "remember\n")
        self.write("Git/shop/.env", "KEY=not-a-known-shape-1\nNODE_ENV=development\n")
        self.write("Git/shop/.gitignore", ".env\n")
        subprocess.run(["git", "init", "-q", str(self.home / "Git/shop")], check=True)

    def memory(self, home):
        return f".claude-work/projects/{str(home).replace('/', '-').replace('.', '-')}--herdr-orchestrator/memory/MEMORY.md"

    def new_home(self, name):
        home = self.root / name
        (home / "bin").mkdir(parents=True)
        for tool, text in (("gh", GH), ("hc", HC)):
            (home / "bin" / tool).write_text(text)
            (home / "bin" / tool).chmod(0o755)
        (home / "visibility").write_text("private\n")
        (home / ".gitconfig").write_text("[user]\nname = t\nemail = t@example.com\n")
        return home

    def write(self, name, text, home=None):
        path = (home or self.home) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def call(self, *args, home=None, code=0):
        home = home or self.home
        env = {key: value for key, value in os.environ.items() if not key.startswith(("HERDR_", "HC_", "XDG_", "CLAUDE", "GIT_"))}
        env.update(HOME=str(home), PATH=f"{home}/bin:{env['PATH']}", HERDR_BACKUP_REPO="owner/name", HERDR_BACKUP_URL=str(self.remote))
        result = subprocess.run([str(HERDR / "bin/herdr-private"), *args], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def pushed(self):
        done = subprocess.run(["git", "-C", str(self.remote), "log", "--oneline", "main"], capture_output=True, text=True)
        return len(done.stdout.splitlines())

    def remote_file(self, name):
        return subprocess.run(["git", "-C", str(self.remote), "show", f"main:{name}"], capture_output=True, text=True, check=True).stdout

    def test_backup_and_restore_in_an_empty_home(self):
        self.assertIn("pushed", self.call("backup"))
        files = subprocess.run(["git", "-C", str(self.remote), "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True).stdout
        self.assertEqual(files.split(), ["memory/MEMORY.md", "orchestrator/briefs/a.md", "orchestrator/ledger.md", "orchestrator/timers.md"])
        self.assertIn("called from [phone]", self.remote_file("orchestrator/ledger.md"))
        self.assertIn("404-822-7763", (self.home / ".herdr/orchestrator/ledger.md").read_text())
        self.assertIn("no change", self.call("backup"))
        (self.home / ".herdr/orchestrator/briefs/a.md").unlink()
        # A part that no longer exists leaves the copy.
        self.write(".herdr/backup/old-part/a.md", "old\n")
        self.call("backup")
        self.assertEqual(self.pushed(), 2)
        self.assertFalse((self.home / ".herdr/backup/old-part").exists())

        new = self.new_home("new")
        self.write(".herdr/orchestrator/timers.md", "my own\n", home=new)
        self.assertIn("2 new, 0 same, 1 kept", self.call("restore", home=new))
        self.assertEqual((new / self.memory(new)).read_text(), "remember\n")
        self.assertIn("# Ledger", (new / ".herdr/orchestrator/ledger.md").read_text())
        self.assertEqual((new / ".herdr/orchestrator/timers.md").read_text(), "my own\n")

    def test_the_private_list_stays_out(self):
        self.write(".herdr/orchestrator/briefs/b.md", "secret plan\n")
        self.write(".herdr/orchestrator/briefs/a.md", "his bank shows 38 USD today\n")
        listed = ".config/herdr-core/backup-leave-out"
        self.write(listed, "# why\n\nfile orchestrator/briefs/b.md\ntext bank shows 38 USD\n")
        self.call("backup")
        self.assertEqual(self.remote_file("orchestrator/briefs/a.md"), "his [left out] today\n")
        self.assertNotIn("b.md", str(list((self.home / ".herdr/backup").rglob("*.md"))))
        self.write(listed, "orchestrator/briefs/b.md\n")
        self.assertIn("neither", self.call("backup", code=1))

    def test_the_check_stops_a_push(self):
        for rule, text in {"github-pat": FAKE_TOKEN, "private key": FAKE_KEY, "value of a .env file": "not-a-known-shape-1",
                           "login in a URL": "http://user:" + "pw12345@proxy.example"}.items():
            with self.subTest(rule=rule):
                self.write(".herdr/orchestrator/briefs/b.md", f"x\nsee {text}\n")
                output = self.call("backup", code=1)
                self.assertIn(f"orchestrator/briefs/b.md:2: {rule}", output)
                self.assertNotIn(text, output)
        self.assertEqual(self.pushed(), 0)

    def test_the_check_finds_what_the_mask_missed(self):
        folder = self.root / "copy"
        folder.mkdir()
        (folder / "a.md").write_text("call 404-822-7763\n")
        self.assertEqual(backup.problems(folder, set()), ["a.md:1: phone number, address, or code"])

    def test_never_pushes_to_a_public_repository(self):
        (self.home / "visibility").write_text("public\n")
        self.assertIn("NOT private", self.call("backup", code=1))
        self.assertEqual(self.pushed(), 0)

    def test_a_blocked_commit_never_leaves_later(self):
        self.call("backup")
        clone = self.home / ".herdr/backup"
        (clone / "leak.md").write_text(FAKE_TOKEN)
        for command in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "leak"]):
            subprocess.run(["git", "-C", str(clone), *command], check=True)
        self.write(".herdr/orchestrator/briefs/c.md", "new\n")
        self.call("backup")
        log = subprocess.run(["git", "-C", str(self.remote), "log", "--name-only", "--format="], capture_output=True, text=True).stdout
        self.assertNotIn("leak.md", log)

    def test_an_empty_machine_does_not_empty_the_backup(self):
        self.call("backup")
        (self.home / ".herdr/orchestrator/ledger.md").unlink()
        self.assertIn("Restore first", self.call("backup", code=1))
        self.assertEqual(self.pushed(), 1)

    def test_the_second_failure_warns(self):
        ledger = self.home / ".herdr/orchestrator/ledger.md"
        self.remote.rename(self.root / "away.git")
        self.call("backup", "--service", code=1)
        self.assertNotIn("backup failed", ledger.read_text())
        self.assertFalse((self.home / "messages").exists())
        self.call("backup", "--service", code=1)
        self.assertIn("backup failed 2 times in a row", ledger.read_text())
        self.assertIn("not from Phillip", (self.home / "messages").read_text())
        (self.root / "away.git").rename(self.remote)
        self.call("backup", "--service")
        self.assertEqual(json.loads((self.home / ".herdr/backup-state.json").read_text())["failures"], 0)


class DoctorTest(unittest.TestCase):
    def test_backup_state(self):
        with tempfile.TemporaryDirectory() as folder:
            home, doctor.HOME = doctor.HOME, Path(folder)
            self.addCleanup(setattr, doctor, "HOME", home)
            self.assertEqual(doctor.backup_state("", 0)[0], "MISSING")
            self.assertEqual(doctor.backup_state("o/n", 0)[0], "MISSING")
            (Path(folder) / ".herdr").mkdir()
            for state, hours, expected in ((0, 20, "ok"), (1, 20, "DIFFERENT"), (0, 60, "DIFFERENT")):
                (Path(folder) / ".herdr/backup-state.json").write_text(json.dumps({"failures": state, "last_success": 1}))
                self.assertEqual(doctor.backup_state("o/n", hours * 3600)[0], expected)


if __name__ == "__main__":
    unittest.main()
