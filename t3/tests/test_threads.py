"""t3() of lib/threads.py: a lock at the token step gets another try, and nothing else does."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scratch import T3
from test_timers import module_of

# What t3 0.1.18 prints when another process holds its database.
LOCKED = """[04:48:28.263] ERROR (#1): ServerAuthSessionTokenIssueError: Failed to issue session token.
  [cause]: PersistenceSqlError: SQL error in AuthSessionRepository.create:query
    [cause]: Error: database is locked"""

# It fails with the text in `error` for the first `fails` calls, and adds each call to `calls`.
STUB = """#!/usr/bin/env python3
import json, pathlib, sys
home = pathlib.Path(__file__).parent
with (home / "calls").open("a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
if len((home / "calls").read_text().splitlines()) <= int((home / "fails").read_text()):
    sys.exit((home / "error").read_text())
print("answer")
"""


class Retry(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="t3-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        (self.home / "t3").write_text(STUB)
        (self.home / "t3").chmod(0o755)
        self.threads = module_of("threads_alone", T3 / "lib/threads.py")
        self.sleep = mock.Mock(side_effect=self.pass_time)
        # A clock of its own, because subprocess uses the real one while it waits for a slow command.
        clock = mock.Mock(monotonic=lambda: self.clock, sleep=self.sleep)
        for patch in (mock.patch.dict(os.environ, PATH=f"{self.home}:{os.environ['PATH']}"),
                      mock.patch.object(self.threads, "time", clock)):
            patch.start()
            self.addCleanup(patch.stop)

    def pass_time(self, pause):
        self.clock += pause + 5  # t3 itself waits 5 seconds for the lock.

    def run_t3(self, fails, error, *args, **more):
        """Return the answer, or the error, and the number of calls."""
        (self.home / "calls").unlink(missing_ok=True)
        (self.home / "fails").write_text(str(fails))
        (self.home / "error").write_text(error)
        self.sleep.reset_mock()
        self.clock = 0
        try:
            answer = self.threads.t3(*args, **more)
        except subprocess.CalledProcessError as failure:
            answer = failure
        calls = [json.loads(line) for line in (self.home / "calls").read_text().splitlines()]
        self.assertTrue(all(call == list(args) for call in calls))
        return answer, len(calls)

    def test_the_machine_of_the_orchestrator_is_not_another_machine(self):
        env = self.home / "local.env"
        env.write_text("HERDR_ROLE=laptop\n")
        with mock.patch.dict(os.environ, HERDR_LOCAL_ENV=str(env)), \
                mock.patch.object(self.threads.subprocess, "run", wraps=subprocess.run) as run:
            self.assertEqual(self.threads.active_on("laptop"), [])
            self.assertNotIn("hc", [call.args[0][0] for call in run.call_args_list])

    def waits(self):
        return [call.args[0] for call in self.sleep.call_args_list]

    def test_a_lock_at_the_token_step_gets_more_tries(self):
        for args in (("auth", "session", "issue", "--token-only"), ("thread", "send", "me", "text")):
            with self.subTest(args):
                self.assertEqual(self.run_t3(8, LOCKED, *args), ("answer\n", 9))  # A lock of 80 seconds.
                self.assertEqual(self.waits(), [5] * 8)

    def test_it_gives_up_and_keeps_the_error(self):
        error, calls = self.run_t3(99, LOCKED, "thread", "list")
        self.assertEqual((calls, self.clock), (19, 180))
        self.assertIn("database is locked", error.stderr)

    def test_no_second_try_after_another_error(self):
        """The server may have the command already, so a second one could start a thread twice."""
        for error in ("SqlError: database is locked", "ERROR: Failed to issue session token.\n[cause]: disk full",
                      "The T3 Code server did not reply, so the change may or may not have been made."):
            with self.subTest(error):
                answer, calls = self.run_t3(1, error, "thread", "start", "folder", "text")
                self.assertEqual((type(answer), calls, self.waits()), (subprocess.CalledProcessError, 1, []))

    def test_a_caller_in_a_hurry_gets_the_error_sooner(self):
        for patience, tries in ((0, 1), (30, 4)):
            with self.subTest(patience):
                self.assertEqual(self.run_t3(99, LOCKED, "thread", "list", patience=patience)[1], tries)


if __name__ == "__main__":
    unittest.main()
