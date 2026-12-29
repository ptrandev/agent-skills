"""t3-wt-archive: it never removes the worktree of an active thread."""

from scratch import T3, ScratchHome


class WorktreeArchive(ScratchHome):
    def setUp(self):
        super().setUp()
        self.removed = self.home / "removed"
        self.stub("herdr-wt-archive", f'echo "$*" >>"{self.removed}"')
        self.projects(("p-shop", self.home / "Git/shop", None), ("p-app", self.home / "Git/app", None))
        self.stub_t3()
        self.busy, self.done = self.home / "worktrees/busy", self.home / "worktrees/done"
        self.busy.mkdir(parents=True)
        self.done.mkdir()
        self.threads({"threadId": "root"}, {"threadId": "done", "worktreePath": str(self.done), "settled": True},
                     {"threadId": "busy", "worktreePath": str(self.busy), "projectId": "p-app"})

    def archive(self, *args, **how):
        return self.run_script(T3 / "bin/t3-wt-archive", *args, **how)

    def refuse(self, *args):
        result = self.archive(*args, exit_code=1)
        self.assertFalse(self.removed.exists())
        return result.stderr

    def test_active_thread(self):
        link = self.home / "link"
        link.symlink_to(self.busy)
        for path in (self.busy, link, f"{self.busy}/", "worktrees/busy"):
            with self.subTest(path=path):
                self.assertIn("the active thread 'busy' uses", self.refuse(path))
                self.assertIn("the active thread 'busy' uses", self.refuse(path, "--force"))

    def test_active_thread_with_a_symlink_as_its_path(self):
        link = self.home / "link"
        link.symlink_to(self.busy)
        self.threads({"threadId": "busy", "worktreePath": str(link)})
        self.assertIn("the active thread 'busy' uses", self.refuse(self.busy))

    def test_settled_thread(self):
        self.archive(self.done)
        self.archive(self.done, "--force")
        self.assertEqual(self.removed.read_text(), f"{self.done}\n{self.done} --force\n")

    def test_no_answer_removes_nothing(self):
        for command in ("list", "show"):
            self.write(self.home / "t3-fails", command)
            self.assertIn("nothing is removed", self.refuse(self.done))
        (self.home / "t3-fails").unlink()
        self.stub("t3", "echo not json")
        self.assertIn("nothing is removed", self.refuse(self.done))
        (self.home / ".t3/userdata/statev2.sqlite").unlink()
        self.assertIn("nothing is removed", self.refuse(self.done))

    def test_list(self):
        self.assertEqual(self.archive("--list").stdout, f"{self.busy}\tbusy\n")
        self.assertFalse(self.removed.exists())

    def test_no_path(self):
        self.assertIn("t3-wt-archive PATH", self.refuse())
