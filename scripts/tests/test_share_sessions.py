"""Shared sessions of the Claude logins: the merge, the links, and the way back."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "share-sessions"


class ShareSessions(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()
        self.put(".claude/projects/-a/one.jsonl", "one")
        self.put(".claude/projects/-a/memory/MEMORY.md", "work fact")
        self.put(".claude-work/file-history/one/x@v1", "old text")
        (self.home / ".claude-work/projects").symlink_to(self.home / ".claude/projects")
        self.put(".claude-team/projects/-a/two.jsonl", "two")
        self.put(".claude-team/projects/-b/two/subagents/s.jsonl", "sub")
        (self.home / ".claude-team/projects/-a/memory").symlink_to(self.home / ".claude-work/projects/-a/memory")
        self.put(".claude-team/.credentials.json", "secret")
        self.put(".claude-team/settings.json", "{}")
        self.put(".claude-personal/settings.json", '{"theme": "dark"}')

    def put(self, name, text):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def run_script(self, command, code=0):
        done = subprocess.run([sys.executable, str(SCRIPT), command], env={**os.environ, "HOME": str(self.home)},
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout + done.stderr

    def tree(self):
        """Each path of the four folders, with its text or its link target."""
        return {str(path.relative_to(self.home)): os.readlink(path) if path.is_symlink() else path.read_text()
                for name in (".claude", ".claude-work", ".claude-team", ".claude-personal")
                for path in (self.home / name).rglob("*") if path.is_symlink() or path.is_file()}

    def test_each_login_sees_every_session(self):
        self.run_script("apply")
        for folder in (".claude", ".claude-work", ".claude-team", ".claude-personal"):
            with self.subTest(folder):
                projects = self.home / folder / "projects"
                self.assertEqual(sorted(path.name for path in projects.glob("*/*.jsonl")), ["one.jsonl", "two.jsonl"])
                self.assertEqual((projects / "-b/two/subagents/s.jsonl").read_text(), "sub")
                self.assertEqual((projects / "-a/memory/MEMORY.md").read_text(), "work fact")
                self.assertEqual((self.home / folder / "file-history/one/x@v1").read_text(), "old text")
                (projects / f"-a/new-{folder}.jsonl").write_text("new")
                (self.home / ".claude/projects" / f"-a/new-{folder}.jsonl").unlink()
        self.assertFalse((self.home / ".claude/projects/-a/memory").is_symlink())
        self.assertEqual(json.loads((self.home / ".claude-personal/settings.json").read_text()),
                         {"theme": "dark", "autoMemoryDirectory": "~/.claude-personal/memory"})
        self.assertEqual((self.home / ".claude-team/settings.json").read_text(), "{}")
        self.assertEqual(self.run_script("apply"), "the sessions are shared already\n")

    def test_backup_is_complete_and_holds_no_login(self):
        before = self.tree()
        self.run_script("apply")
        backup, = (self.home / ".claude-backups").iterdir()
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        found = {str(path.relative_to(backup)) for path in backup.rglob("*") if path.is_symlink() or path.is_file()}
        self.assertEqual(found, set(before) - {".claude-team/.credentials.json"})
        self.assertTrue((self.home / ".claude-team/.credentials.json").exists())

    def test_different_files_with_one_name_both_stay(self):
        self.put(".claude-team/projects/-a/one.jsonl", "other")
        (self.home / ".claude-team/projects/-a/memory").unlink()
        self.put(".claude-team/projects/-a/memory/MEMORY.md", "team fact")
        self.assertEqual(self.run_script("apply").count("conflict: "), 2)
        self.assertEqual((self.home / ".claude-team/projects/-a/one.jsonl").read_text(), "one")
        self.assertEqual((self.home / ".claude-team/projects/-a/memory/MEMORY.md").read_text(), "work fact")
        kept = next((self.home / ".claude-backups").iterdir()) / "conflicts/.claude-team/projects/-a"
        self.assertEqual((kept / "one.jsonl").read_text(), "other")
        self.assertEqual((kept / "memory/MEMORY.md").read_text(), "team fact")

    def test_undo_puts_everything_back(self):
        before = self.tree()
        self.run_script("apply")
        self.run_script("undo")
        self.assertEqual({name: text for name, text in self.tree().items() if name != ".claude-personal/settings.json"},
                         {name: text for name, text in before.items() if name != ".claude-personal/settings.json"})
        self.assertEqual(json.loads((self.home / ".claude-personal/settings.json").read_text()), {"theme": "dark"})
        self.run_script("undo", code=1)

    def test_undo_keeps_what_was_written_after_the_change(self):
        self.run_script("apply")
        with (self.home / ".claude-personal/projects/-a/two.jsonl").open("a") as session:
            session.write(" and more")
        rewritten = self.put(".claude/projects/-b/two/subagents/new", "sub again")
        rewritten.replace(self.home / ".claude/projects/-b/two/subagents/s.jsonl")
        self.put(".claude-team/projects/-a/three.jsonl", "three")
        self.run_script("undo")
        self.assertEqual((self.home / ".claude-team/projects/-a/two.jsonl").read_text(), "two and more")
        self.assertEqual((self.home / ".claude-team/projects/-b/two/subagents/s.jsonl").read_text(), "sub")
        self.assertEqual((self.home / ".claude/projects/-b/two/subagents/s.jsonl").read_text(), "sub again")
        self.assertEqual((self.home / ".claude/projects/-a/three.jsonl").read_text(), "three")

    def test_a_live_session_stops_the_change(self):
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        before = self.put(f".claude-team/sessions/{other.pid}.json", "{}") and self.tree()
        self.assertIn("a session runs in ~/.claude-team", self.run_script("apply", code=1))
        self.assertEqual(self.tree(), before)
        # The session that runs the script does not stop it.
        (self.home / f".claude-team/sessions/{other.pid}.json").rename(self.home / f".claude-team/sessions/{os.getpid()}.json")
        self.run_script("apply")


if __name__ == "__main__":
    unittest.main()
