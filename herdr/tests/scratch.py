"""A scratch Herdr Core session with its own home folder and inert agents."""

import json
import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
ORCHESTRATOR = "scratch-orchestrator"
TASK = "Preserve the release review gate. Ask Phillip before public release."

# Stands in for claude and codex. It records its start, runs its session-start hook, keeps a transcript,
# and reports its status. It exits at the end of its input.
AGENT = '''#!/usr/bin/env python3
import json, os, re, subprocess, sys, time, uuid
from pathlib import Path
name, args, home = Path(sys.argv[0]).name, sys.argv[1:], Path.home()
if name == "claude" and "--print" not in args and (Path(os.environ.get("CLAUDE_CONFIG_DIR", "/none")) / "broken").exists():
    sys.exit("This login does not start")
if "--print" in args:
    own = home / f"usage{Path(os.environ['CLAUDE_CONFIG_DIR']).name}.jsonl"
    sys.exit(subprocess.call(["cat", str(own if own.exists() else home / "usage.jsonl")]))
if args[:1] == ["app-server"]:
    limits = home / "codex-used"
    used = int(limits.read_text()) if limits.exists() else 0
    for line in sys.stdin:
        if json.loads(line).get("id") == 1:
            print(json.dumps({"id": 1, "result": {"ordinaryUsageAllowed": used < 100, "rateLimits": {
                "primary": {"usedPercent": used}, "secondary": None, "credits": {"hasCredits": True}}}}), flush=True)
    sys.exit()
if args[:2] == ["auth", "status"]:
    signed_in = not (Path(os.environ["CLAUDE_CONFIG_DIR"]) / "signed-out").exists()
    print(json.dumps({"loggedIn": signed_in, "subscriptionType": "max"}, indent=2))
    sys.exit(not signed_in)
if "--settings" in args and Path(args[args.index("--settings") + 1]).is_file():
    settings = [Path(args[args.index("--settings") + 1]).read_text()]
else:
    settings = [arg for arg in args if "SessionStart" in arg]
if name == "claude":
    profile = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude"))
    folder = profile / "projects" / re.sub("[^a-zA-Z0-9-]", "-", os.getcwd())
    pattern = "{}.jsonl"
    resumed = args[args.index("--resume") + 1] if "--resume" in args else None
    if "--continue" in args:
        resumed = max(folder.glob("*.jsonl"), key=lambda path: path.stat().st_mtime).stem
    hook = json.loads(settings[0])["hooks"]["SessionStart"][0]["hooks"][0]["command"] if settings else None
else:
    folder = home / ".codex/sessions"
    pattern = "rollout-{}.jsonl"
    resumed = args[args.index("resume") + 1] if "resume" in args else None
    hook = re.search('command="(.*?)"}', settings[0])[1] if settings else None
session = resumed or str(uuid.uuid4())
transcript = folder / pattern.format(session)
if resumed and not transcript.exists():
    sys.exit("No conversation found with session ID: " + session)
folder.mkdir(parents=True, exist_ok=True)
if hook:
    event = {"session_id": session, "transcript_path": str(transcript)}
    subprocess.run(hook, shell=True, input=json.dumps(event), text=True, check=True)
if name == "claude":
    (profile / "sessions").mkdir(exist_ok=True)
    (profile / "sessions" / f"{os.getpid()}.json").write_text(json.dumps(
        {"sessionId": session, "cwd": os.getcwd(), "startedAt": time.time()}))
if not (home / "no-transcript").exists():
    held = transcript.open("a")
    held.write("Wait for a review before release.\\n")
    held.flush()
start = {"terminal": os.environ["HC_TERMINAL_ID"], "agent": name, "args": args, "cwd": os.getcwd(),
         "session": session, "transcript": str(transcript), "token": "OSC7577_TOKEN" in os.environ,
         "profile": os.environ.get("CLAUDE_CONFIG_DIR"), "memory": os.environ.get("HERDR_MEMORY_DIR")}
with (home / "starts.jsonl").open("a") as log:
    log.write(json.dumps(start) + "\\n")
app = {"claude": "claude-code", "codex": "codex"}[name]
print(f"\\033]7501;state=idle:app={app}\\033\\\\", end="", flush=True)
# An input box as Claude Code draws it. The terminal echoes the keys into it.
box = "\\033[2J\\033[H" + "\u2500" * 20 + " name \u2500\\n\u276f \\n" + "\u2500" * 20 + "\\n\\033[2A\\033[2C"
print(box, end="", flush=True)
for line in sys.stdin:
    with (home / "messages.jsonl").open("a") as log:
        log.write(json.dumps({"session": session, "text": line.strip()}) + "\\n")
    if match := re.search("Write (\\S+) now", line):
        Path(match[1]).write_text("Phillip waits for the release review.\\n")
    print(box, end="", flush=True)
'''


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class ScratchSession(unittest.TestCase):
    def setUp(self):
        self.home = self.enter_temp()
        runtime = self.enter_temp()
        self.dir = self.home / "orchestrator"
        self.dir.mkdir()
        self.config = self.home / "local.env"
        self.config.write_text("HERDR_ROLE=desktop\nHERDR_AGENT=claude\nHERDR_WORKER_PROFILE=ultra\n")
        self.worktree = self.home / "work"
        self.worktree.mkdir()

        # hc puts the login shell's PATH first for new programs, so the profile provides the agents.
        self.stubs = self.home / "stub-bin"
        self.stubs.mkdir()
        for command in ("claude", "codex"):
            (self.stubs / command).write_text(AGENT)
            (self.stubs / command).chmod(0o700)
        for profile in (".profile", ".bash_profile", ".bashrc", ".zprofile", ".zshrc"):
            (self.home / profile).write_text(f'export PATH="{self.stubs}:{os.environ["PATH"]}"\n')

        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("HC_", "HERDR_", "CLAUDE", "OSC7577"))}
        self.env.update({
            "HOME": str(self.home),
            "PATH": f"{self.stubs}:{os.environ['PATH']}",
            "HC_SESSION": f"scratch-{runtime.name[-8:]}",
            "XDG_CONFIG_HOME": str(self.home / "config"),
            "XDG_STATE_HOME": str(self.home / "state"),
            "XDG_RUNTIME_DIR": str(runtime),
            "HERDR_ORCHESTRATOR_NAME": ORCHESTRATOR,
            "HERDR_ORCHESTRATOR_DIR": str(self.dir),
            "HERDR_LOCAL_ENV": str(self.config),
            "HERDR_MEMORY_DIR": str(self.home / "memory"),
        })
        self.assertEqual(json.loads(self.call("hc", "ls", "--json"))["terminals"], [])
        self.addCleanup(self.call, "hc", "server", "stop")

    def enter_temp(self):
        directory = tempfile.TemporaryDirectory(prefix="ht-", ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        return Path(directory.name).resolve()

    def call(self, *args, exit_code=0):
        result = subprocess.run(args, env=self.env, cwd=self.home, stdin=subprocess.DEVNULL,
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, exit_code, result.stderr)
        return result.stdout

    def get(self, name):
        return json.loads(self.call("hc", "get", name, "--json"))

    def wait_until(self, what, ready, seconds=15):
        deadline = time.monotonic() + seconds
        while not ready():
            self.assertLess(time.monotonic(), deadline, f"timed out: {what}")
            time.sleep(0.05)

    def starts(self, terminal):
        """The agent starts in a terminal, given its hc record."""
        log = self.home / "starts.jsonl"
        lines = log.read_text().splitlines() if log.exists() else []
        return [start for start in map(json.loads, lines) if start["terminal"] == terminal["address"]]

    def wait_for_agent(self, name, starts=1):
        """Wait until the terminal ran this many agents and hc knows the last one."""
        terminal = self.get(name)
        self.wait_until(f"agent start {starts} in {name}", lambda: len(self.starts(terminal)) >= starts)
        self.wait_until(f"the status of {name}", lambda: self.get(name).get("status"))
        return self.get(name)

    def start_orchestrator(self):
        self.call(str(BIN / "herdr-orchestrator"), "--ensure")
        return self.wait_for_agent(ORCHESTRATOR)

    def start_worker(self, name, parent, *options):
        self.call(str(BIN / "herdr-worker"), "--name", name, "--cwd", str(self.worktree),
                  "--parent", parent, "--on", "local", *options, TASK)
        return self.wait_for_agent(name)

    def lose_machine(self):
        """Kill this scratch core and its terminals without a shutdown, then start the core again."""
        status = json.loads(self.call("hc", "server", "status"))
        terminals = json.loads(self.call("hc", "ls", "--json"))["terminals"]
        programs = [self.get(row["address"])["pid"] for row in terminals]
        for pid in [status["pid"], *(holder["pid"] for holder in status["holders"]), *programs]:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # It ended with its holder.
        self.wait_until("the core is gone", lambda: not alive(status["pid"]))
        self.call("hc", "server", "start")
