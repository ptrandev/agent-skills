"""t3-worktree-setup: the env files and the hook of the repo."""

import shutil

from scratch import HERDR, T3, ScratchHome


class WorktreeSetup(ScratchHome):
    def setUp(self):
        super().setUp()
        # A copy of the herdr folder, so that a test can add a hook. The script finds it through herdr-wt-new.
        self.herdr = self.home / "herdr"
        shutil.copytree(HERDR / "lib", self.herdr / "lib")
        self.write(self.herdr / "bin/herdr-wt-new", "#!/bin/sh\n", 0o755)
        (self.stubs / "herdr-wt-new").symlink_to(self.herdr / "bin/herdr-wt-new")
        self.clone, self.worktree = self.home / "Git/shop", self.home / "worktrees/any-name"
        self.write(self.clone / ".gitignore", ".env*\nnode_modules/\n*.key\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "start")
        self.git("worktree", "add", "-q", "-b", "fix", self.worktree)
        for name in (".env", "web/.env.local", "a.key", "node_modules/x/.env", "web/node_modules/x/.env"):
            self.write(self.clone / name, f"{name}\n")
        self.env.update(T3CODE_PROJECT_ROOT=str(self.clone), T3CODE_WORKTREE_PATH=str(self.worktree))

    def git(self, *args):
        self.run_script("git", "-C", self.clone, *args)

    def copied(self):
        self.run_script(T3 / "bin/t3-worktree-setup")
        return {str(path.relative_to(self.worktree)) for path in self.worktree.rglob("*")
                if path.is_file() and path.name not in (".git", ".gitignore")}

    def test_copies_ignored_env_files(self):
        self.write(self.clone / "not-ignored.txt", "x\n")
        self.assertEqual(self.copied(), {".env", "web/.env.local"})
        self.assertEqual((self.worktree / "web/.env.local").read_text(), "web/.env.local\n")

    def test_worktreeinclude_picks_the_files(self):
        self.write(self.clone / ".worktreeinclude", "*.key\n")
        self.assertEqual(self.copied(), {"a.key"})

    def test_runs_the_hook_of_the_repo(self):
        self.write(self.herdr / "repos/shop.sh", "setup() { pwd >hook-ran; }\n")
        self.assertIn("hook-ran", self.copied())
        self.assertEqual((self.worktree / "hook-ran").read_text(), f"{self.worktree}\n")

    def test_failed_hook_fails_the_setup(self):
        self.write(self.herdr / "repos/shop.sh", "setup() { false; echo late >late; }\n")
        self.run_script(T3 / "bin/t3-worktree-setup", exit_code=1)
        self.assertFalse((self.worktree / "late").exists())

    def test_needs_the_variables_of_t3(self):
        del self.env["T3CODE_WORKTREE_PATH"]
        result = self.run_script(T3 / "bin/t3-worktree-setup", exit_code=1)
        self.assertIn("T3CODE_WORKTREE_PATH", result.stderr)
