"""t3-worker: the JSON for t3_thread_launch, the login, and the refusals."""

import json

from scratch import T3, ScratchHome


class Worker(ScratchHome):
    def setUp(self):
        super().setUp()
        self.brief = self.write(self.home / ".herdr/orchestrator/briefs/fix.md", "Fix it.\n")
        self.reports = self.home / ".herdr/reports"
        self.worktree = self.home / "worktrees/shop/fix"
        self.made = self.home / "wt-new-calls"
        self.stub("herdr-wt-new", f'echo "$*" >>"{self.made}"; echo "copied .env"; echo "{self.worktree}"')
        self.usage("team")
        self.projects(("p-shop", self.home / "Git/shop", None), ("p-reports", self.reports, None),
                      ("p-gone", self.home / "Git/gone", "2026-12-01"))

    def usage(self, pick="", codex_room=True):
        self.stub("herdr-claude-usage", f"""case "$1" in
  --pick) echo "{pick}"; [ -n "{pick}" ] || {{ echo "both are full" >&2; exit 3; }} ;;
  --codex-room) echo "ChatGPT plan at 97%"; exit {0 if codex_room else 3} ;;
  *) exit 9 ;;
esac""")

    def worker(self, *options, repo=True, effort="high", exit_code=0):
        place = ("--repo", "shop", "--branch", "ptrandev/fix") if repo else ()
        return self.run_script(T3 / "bin/t3-worker", "--name", "fix", *place, "--model", "opus",
                               "--effort", effort, "--parent", "thread-1", *options, exit_code=exit_code)

    def launch(self, *options, **how):
        return json.loads(self.worker(*options, **how).stdout)

    def refuse(self, *options, **how):
        """A refusal prints no JSON and leaves no worktree or report folder."""
        result = self.worker(*options, exit_code=1, **how)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.made.exists())
        self.assertFalse(self.reports.exists())
        return result.stderr

    def test_worker_with_a_repo(self):
        launch = self.launch("--unattended")
        message = launch.pop("message")
        self.assertEqual(launch, {
            "projectId": "p-shop",
            "title": "fix",
            "modelSelection": {"instanceId": "claude_team", "model": "claude-opus-5-6",
                               "options": [{"id": "effort", "value": "high"}]},
            "runtimeMode": "full-access",
            "workspaceStrategy": {"type": "existing_worktree", "worktreePath": str(self.worktree),
                                  "branch": "ptrandev/fix"},
            "notifyOnCompletion": False,
        })
        self.assertEqual(self.made.read_text(), "shop ptrandev/fix\n")
        for part in (str(self.brief), "Parent thread: thread-1.", "Mode: unattended.", f"Your folder: {self.worktree}"):
            self.assertIn(part, message)

    def test_a_worker_that_needs_its_login_keeps_it(self):
        pins = self.home / ".herdr/orchestrator/t3-pins.json"
        for options, expected in ((("--profile", "ultra"), "ultra"), ((), None), (("--chrome",), "ultra"),
                                  (("--profile", "team"), None), (("--agent", "codex"), "chatgpt")):
            with self.subTest(options):
                self.launch(*options)
                self.assertEqual(json.loads(pins.read_text()).get("fix") if pins.exists() else None, expected)

    def test_routine_check_writes_to_the_digest(self):
        self.write(self.home / ".herdr/orchestrator/t3-thread", "boss\n")
        message = self.launch("--routine")["message"]
        self.assertIn('Parent thread: boss. This is a routine check, so the part "Routine checks"', message)
        self.assertNotIn("Report with t3_thread_send", message)
        self.assertIn("Report with t3_thread_send", self.launch()["message"])

    def test_worker_without_a_repo(self):
        launch = self.launch(repo=False)
        self.assertEqual(launch["projectId"], "p-reports")
        self.assertEqual(launch["workspaceStrategy"], {"type": "root"})
        self.assertIn(f"Your folder: {self.reports}/fix", launch["message"])
        self.assertIn("Mode: attended.", launch["message"])
        self.assertTrue((self.reports / "fix").is_dir())
        self.assertFalse(self.made.exists())

    def test_git_root_from_local_env(self):
        self.write(self.home / ".config/herdr-core/local.env", 'HERDR_GIT_ROOT="$HOME/Code"\n')
        self.assertIn(f"no project for {self.home}/Code/shop", self.refuse())

    def test_login(self):
        for pick, options, instance in (
            ("team", (), "claude_team"), ("ultra", (), "claudeAgent"), ("team", ("--profile", "ultra"), "claudeAgent"),
            ("ultra", ("--profile", "team"), "claude_team"), ("team", ("--chrome",), "claudeAgent"),
            ("", ("--agent", "codex"), "codex"),
        ):
            with self.subTest(pick=pick, options=options):
                self.usage(pick)
                self.assertEqual(self.launch(*options)["modelSelection"]["instanceId"], instance)

    def test_codex_worker(self):
        for tier, effort, model, expected in (
            ("opus", "high", "gpt-6.3-astra", "medium"),
            ("opus", "low", "gpt-6.3-astra", "low"),
            ("sonnet", "high", "gpt-6.2-sol", "high"),
        ):
            with self.subTest(tier=tier, effort=effort):
                launch = self.launch("--agent", "codex", "--model", tier, effort=effort)
                self.assertEqual(launch["modelSelection"], {
                    "instanceId": "codex", "model": model,
                    "options": [{"id": "reasoningEffort", "value": expected}],
                })
                self.assertIn(f"{self.home}/.t3/setup/session.md", launch["message"])

    def test_full_plans_refuse(self):
        self.usage("", codex_room=False)
        self.assertIn("ChatGPT plan at 97%", self.refuse("--agent", "codex"))
        self.assertIn("both are full", self.refuse())

    def test_chrome_refuses_other_logins(self):
        self.assertIn("--chrome needs the ultra login", self.refuse("--chrome", "--profile", "team"))
        self.assertIn("--chrome needs the ultra login", self.refuse("--chrome", "--agent", "codex"))

    def test_xhigh_needs_why(self):
        self.assertIn("--why", self.refuse(effort="xhigh"))
        self.assertIn("--why", self.refuse("--why", "high failed", "--model", "sonnet", effort="xhigh"))
        launch = self.launch("--why", "high failed", effort="xhigh")
        self.assertEqual(launch["modelSelection"]["options"], [{"id": "effort", "value": "xhigh"}])
        self.assertIn("Effort: xhigh", launch["message"])

    def test_why_does_not_raise_a_lower_effort(self):
        self.assertNotIn("xhigh", self.launch("--why", "high failed")["message"])

    def test_missing_brief_or_project_leaves_no_worktree(self):
        self.assertIn("no project for", self.refuse("--repo", "other"))
        self.assertIn("no project for", self.refuse("--repo", "gone"))
        self.brief.unlink()
        self.assertIn("write the brief first", self.refuse())

    def test_failed_worktree_prints_no_json(self):
        self.stub("herdr-wt-new", "exit 1")
        self.assertEqual(self.worker(exit_code=1).stdout, "")

    def test_existing_worktree(self):
        shop, tree = self.home / "Git/shop", self.home / "trees/fix"
        for command in (("init", "-q", shop), ("-C", shop, "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-q", "--allow-empty", "-m", "x"), ("-C", shop, "worktree", "add", "-q", "-b", "old", tree)):
            self.run_script("git", *command)
        launch = self.launch("--cwd", tree, "--hidden", repo=False)
        self.assertEqual((launch["projectId"], launch["workspaceStrategy"]),
                         ("p-shop", {"type": "existing_worktree", "worktreePath": str(tree), "branch": "old"}))
        self.assertIn(f"Your folder: {tree}", launch["message"])
        plain = self.home / "plain"
        plain.mkdir()
        self.assertEqual(self.launch("--cwd", plain, repo=False)["projectId"], "p-reports")
        self.assertFalse(self.made.exists())
        self.worker("--cwd", self.home / "nothing", repo=False, exit_code=1)

    def test_name_of_an_active_thread(self):
        self.stub_t3()
        self.threads({"threadId": "t", "title": "fix"})
        self.assertIn("an active thread has the name fix", self.refuse())

    def local_env(self, text):
        self.write(self.home / ".config/herdr-core/local.env", text)

    def test_defaults_from_local_env(self):
        self.usage("team", codex_room=True)
        self.local_env("HERDR_WORKER_PROFILE=work\n")
        self.assertEqual(self.launch()["modelSelection"]["instanceId"], "claudeAgent")
        self.local_env("HERDR_AGENT=codex\nHERDR_CODEX_WORKER_MODEL=gpt-x\n")
        self.assertEqual(self.launch()["modelSelection"]["model"], "gpt-x")
        self.assertEqual(self.launch("--agent", "claude")["modelSelection"]["instanceId"], "claude_team")
        self.made.unlink()
        self.local_env("HERDR_WORKER_PROFILE=personal\n")
        self.worker(exit_code=1)

    def test_chatgpt_when_both_claude_logins_are_full(self):
        self.usage("", codex_room=True)
        launch = self.launch()
        self.assertEqual(launch["modelSelection"]["instanceId"], "codex")
        self.assertIn("session.md", launch["message"])

    def other_machine(self, status="reachable", place="laptop"):
        """hc runs the command here, so that the script calls itself."""
        self.write(self.home / ".t3/userdata/environment-id", "env-desktop\n")
        links = json.dumps([{"label": "Laptop", "environmentId": "env-laptop", "status": status}])
        self.stub("t3", f"[ $1 = environment ] && echo '{links}' || echo '[]'")
        self.stub("herdr-place", f"echo {place}")
        self.stub("hc", 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"')
        self.write(self.home / ".local/bin/t3-worker", (T3 / "bin/t3-worker").read_text(), 0o755)

    def test_worker_on_another_machine(self):
        self.other_machine()
        for option in ("laptop", "auto"):
            with self.subTest(option):
                launch = self.launch("--on", option, "--ship")
                self.assertEqual((launch["environmentId"], launch["projectId"]), ("env-laptop", "p-shop"))
                self.assertIn("Parent thread: thread-1.", launch["message"])
                self.assertIn("pass environmentId env-desktop", launch["message"])
                self.assertIn("Mode: ship.", launch["message"])
        self.assertEqual(self.brief.read_text(), "Fix it.\n")

    def test_auto_can_stay_here(self):
        self.other_machine(place="local")
        self.assertNotIn("environmentId", self.launch("--on", "auto"))

    def test_other_machine_without_a_link(self):
        self.other_machine(status="unreachable")
        self.refuse("--on", "laptop")

    def test_memory_link(self):
        # The script finds lib/profiles.py next to the folder of herdr-claude-usage.
        calls = self.home / "memory-calls"
        for end in ("", "sys.exit('no memory')"):
            self.write(self.home / "lib/profiles.py", f"import sys\nopen({str(calls)!r}, 'a').write("
                       f"' '.join(sys.argv[1:]) + '\\n')\nprint('linked')\n{end}\n")
            with self.subTest(end=end):
                self.assertEqual(self.launch()["modelSelection"]["instanceId"], "claude_team")
                self.assertEqual(calls.read_text(), f"memory {self.home}/.claude-team {self.worktree}\n")
                calls.unlink()
                self.launch(repo=False)
                self.assertEqual(calls.read_text(), f"memory {self.home}/.claude-team {self.reports}\n")
                calls.unlink()
        self.launch("--profile", "ultra")
        self.assertFalse(calls.exists())
