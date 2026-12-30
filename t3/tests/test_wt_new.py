"""herdr-wt-new: the fetch with the login of gh, several starts at once, and a failed setup."""

import shutil
import subprocess

from scratch import HERDR, ScratchHome


class WorktreeNew(ScratchHome):
    def setUp(self):
        super().setUp()
        self.clone = self.home / "Git/shop"
        work = self.home / "work"
        for command in (("init", "-q", "-b", "main", work),
                        ("-C", work, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x"),
                        ("clone", "-q", "--bare", work, self.home / "origin.git"), ("clone", "-q", self.home / "origin.git", self.clone)):
            self.run_script("git", *command)
        # A copy of the herdr folder, so that a test can add a hook.
        self.herdr = self.home / "herdr"
        for name in ("bin", "lib"):
            shutil.copytree(HERDR / name, self.herdr / name)
        self.script = self.herdr / "bin/herdr-wt-new"

    def test_starts_at_once_take_turns(self):
        """A fetch that finds another fetch at work fails, as git does with "cannot lock ref"."""
        git, busy = shutil.which("git"), self.home / "busy"
        self.stub("gh", "exit 1")
        self.stub("git", f"""case " $* " in *" fetch "*)
  printf '%s\\n' "$*" "$GIT_TERMINAL_PROMPT" >>"{self.home}/fetches"
  mkdir "{busy}" || exit 1
  sleep 0.2; rmdir "{busy}" ;;
esac
exec "{git}" "$@\"""")
        runs = [subprocess.Popen([self.script, "shop", f"ptrandev/w{n}"], env=self.env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for n in range(4)]
        for n, run in enumerate(runs):
            output, errors = run.communicate(timeout=30)
            self.assertEqual(run.returncode, 0, errors)
            self.assertEqual(output.splitlines()[-1], f"{self.home}/.herdr/worktrees/shop/ptrandev-w{n}")
        fetches = (self.home / "fetches").read_text().splitlines()
        self.assertEqual(len(fetches), 8)
        self.assertIn("credential.https://github.com.helper=!gh auth git-credential", fetches[0])
        self.assertEqual(fetches[1], "0")
        self.assertNotIn("credential", (self.clone / ".git/config").read_text())

    def test_failed_fetch(self):
        shutil.rmtree(self.home / "origin.git")
        self.run_script(self.script, "shop", "ptrandev/x", exit_code=128)
        self.assertFalse((self.home / ".herdr/worktrees").exists())

    def test_failed_setup_names_the_worktree(self):
        self.write(self.herdr / "repos/shop.sh", "setup() { set -e; false; }\n")
        errors = self.run_script(self.script, "shop", "ptrandev/x", exit_code=1).stderr
        self.assertIn("/.herdr/worktrees/shop/ptrandev-x stays", errors)
