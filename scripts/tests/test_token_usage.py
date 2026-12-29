"""The login that a session counts for."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "token-usage"


class TokenUsage(unittest.TestCase):
    def test_a_shared_session_counts_for_the_login_that_started_it(self):
        with tempfile.TemporaryDirectory() as scratch:
            home = Path(scratch).resolve()
            sessions = home / ".claude/projects/-a"
            sessions.mkdir(parents=True)
            for name in (".claude-work", ".claude-team", ".claude-personal"):
                (home / name).mkdir()
                (home / name / "projects").symlink_to(home / ".claude/projects")
                (home / name / ".claude.json").write_text(json.dumps({"oauthAccount": {"organizationUuid": f"org{name}"}}))
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for session, owner in (("one", "org.claude-team"), ("two", "org.claude-work"), ("old", None)):
                rows = [{"type": "session-owner", "organizationUuid": owner}] if owner else []
                rows.append({"type": "assistant", "timestamp": now, "sessionId": session, "message": {
                    "id": session, "model": "claude", "usage": {"output_tokens": 5}}})
                (sessions / f"{session}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            agents = sessions / "one/subagents"
            agents.mkdir(parents=True)
            (agents / "agent-a.jsonl").write_text(json.dumps({
                "type": "assistant", "timestamp": now, "sessionId": "one", "isSidechain": True,
                "message": {"id": "sub", "model": "claude", "usage": {"output_tokens": 5}}}) + "\n")
            done = subprocess.run([sys.executable, str(SCRIPT), "--json"], env={**os.environ, "HOME": str(home)},
                                  capture_output=True, text=True, check=True)
            calls = {(row["profile"], row["kind"]): row["calls"] for row in json.loads(done.stdout)["rows"]}
            self.assertEqual(calls, {(".claude-team", "main"): 1, (".claude-team", "subagent"): 1,
                                     (".claude-work", "main"): 1, (".claude", "main"): 1, ("all", "all"): 4})


if __name__ == "__main__":
    unittest.main()
