"""t3-takeover: which worker moves, where it goes, and what never moves."""

import json
import shutil
import time
from datetime import datetime, timezone

from scratch import HERDR, T3, ScratchHome

INSTANCES = {"ultra": "claudeAgent", "team": "claude_team", "chatgpt": "codex"}
FULL, ROOM = 99, 10


class Takeover(ScratchHome):
    def setUp(self):
        super().setUp()
        self.folder = self.home / ".herdr/orchestrator"
        self.write(self.folder / "t3-thread", "me\n")
        self.projects(("p", self.folder, None))
        self.log = self.home / "calls"
        shutil.copytree(HERDR / "lib", self.home / "herdr/lib", ignore=shutil.ignore_patterns("__pycache__"))
        self.write(self.home / "herdr/bin/herdr-claude-usage", "#!/bin/sh\nexit 9\n", 0o755)
        (self.stubs / "herdr-claude-usage").symlink_to(self.home / "herdr/bin/herdr-claude-usage")
        self.usage(FULL, FULL, ROOM)

    def usage(self, ultra, team, chatgpt):
        for name, week in (("ultra", ultra), ("team", team)):
            usage = {"used_percentage": week, "session_percentage": 0, "resets_at": None, "session_resets_at": None}
            self.write(self.home / f".cache/herdr/claude-usage-{name}.json", json.dumps({"at": time.time(), "usage": usage}))
        answer = {"id": 1, "result": {"ordinaryUsageAllowed": True, "rateLimits": {"primary": {"usedPercent": chatgpt}}}}
        self.stub("codex", f"echo '{json.dumps(answer)}'; cat >/dev/null")

    def workers(self, *workers):
        updated = datetime.fromtimestamp(time.time() - 900, timezone.utc).isoformat().replace("+00:00", "Z")
        base = {"projectId": "p", "createdBy": "agent", "status": "failed", "settled": False, "waitingForInput": False,
                "model": "claude-opus-5-6", "updatedAt": updated}
        threads = [{**base, "threadId": title, "title": title, **more, "providerInstanceId": INSTANCES[login]}
                   for title, login, more in workers]
        self.write(self.home / "threads.json", json.dumps(threads))
        self.stub("t3", f"""case "$2 $*" in
  list*) cat {self.home}/threads.json ;;
  configure*--json) echo '{{"options":[{{"id":"effort","value":"medium"}}]}}' ;;
  show*) echo '{{"thread":{{"status":"failed"}}}}' ;;
  *) python3 -c 'import json,sys;print(json.dumps(sys.argv[1:]))' "$@" >>{self.log} ;;
esac""")

    def run_it(self, *args, exit_code=0):
        self.log.unlink(missing_ok=True)
        self.output = self.run_script(T3 / "bin/t3-takeover", *args, exit_code=exit_code).stdout
        return [json.loads(line)[1:] for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def targets(self, calls):
        return {call[1]: call[3] for call in calls if call[0] == "configure"}

    def test_order_of_the_logins(self):
        for room, source, target in (
            ((FULL, ROOM, ROOM), "ultra", "claude_team"), ((ROOM, FULL, ROOM), "team", "claudeAgent"),
            ((FULL, FULL, ROOM), "team", "codex"), ((FULL, FULL, FULL), "team", None), ((ROOM, ROOM, ROOM), "team", None),
        ):
            with self.subTest(room=room, source=source):
                self.usage(*room)
                self.workers(("fix", source, {}))
                self.assertEqual(self.targets(self.run_it("--auto")), {"fix": target} if target else {})

    def test_what_never_moves(self):
        self.workers(("me", "team", {}), ("hand", "team", {"createdBy": "user"}), ("done", "team", {"status": "completed"}),
                     ("busy", "team", {"status": "running"}), ("asks", "team", {"waitingForInput": True}))
        self.assertEqual(self.run_it("--auto"), [])

    def test_to_chatgpt_and_back(self):
        self.workers(("fix", "team", {}))
        configure, send = self.run_it("--auto")
        self.assertEqual(configure[2:], ["--provider", "codex", "--model", "gpt-6.3-astra", "--option", "reasoningEffort=medium"])
        self.assertEqual(send[1:3], ["fix", "--fresh"])
        self.assertIn("fix: moved from team to chatgpt", (self.folder / "digest.md").read_text())  # No message for a move.
        self.usage(FULL, ROOM, ROOM)
        self.workers(("fix", "chatgpt", {"status": "completed", "model": "gpt-6.3-astra"}),
                     ("codex-on-purpose", "chatgpt", {"status": "completed"}))
        configure = self.run_it("--auto")[0]
        self.assertEqual(configure[2:], ["--provider", "claude_team", "--model", "claude-opus-5-6", "--option", "effort=medium"])
        self.assertEqual(self.targets(self.run_it("--auto")), {})

    def test_team_gets_no_old_conversation(self):
        self.usage(FULL, ROOM, ROOM)
        self.workers(("fix", "ultra", {}))
        text = self.run_it("--auto")[1][3]
        self.assertIn("Do not open old transcripts", text)
        self.assertNotIn("t3 thread show", text)

    def test_paid_credits_warning_comes_once(self):
        self.usage(FULL, FULL, FULL)
        self.workers(("fix", "chatgpt", {"status": "running"}))
        calls = self.run_it("--auto")
        self.assertEqual((len(calls), "Interrupt now: fix" in calls[0][2]), (1, True))
        self.assertEqual(self.run_it("--auto"), [])

    def test_by_hand(self):
        self.usage(ROOM, ROOM, FULL)
        self.workers(("fix", "team", {}))
        self.assertEqual(self.targets(self.run_it("fix", "--to", "ultra")), {"fix": "claudeAgent"})
        self.assertEqual(self.run_it("fix", "--to", "chatgpt", exit_code=1), [])
        self.assertEqual(self.run_it("other", "--to", "ultra", exit_code=1), [])

    def test_dry_run(self):
        self.workers(("fix", "team", {}))
        self.assertEqual(self.run_it("--dry-run"), [])
        self.assertIn("would move fix to chatgpt", self.output)
        self.assertFalse((self.folder / "t3-takeover.json").exists())
