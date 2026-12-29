"""Move the live orchestrator between the Claude logins ultra and team, in its own terminal.

  herdr-orchestrator-login --auto               move when the rules below say so. The timer runs it every 5 minutes
  herdr-orchestrator-login --dry-run            print the login, the limits, and what --auto does now. Change nothing
  herdr-orchestrator-login --to team|ultra      move now, at the end of the current turn

From ultra to team: the week of ultra is at 98%, or its 5-hour window is at 98% and stays so for more than
30 minutes, or the session shows a usage stop. Team must have room.
Back to ultra: ultra has room, and the orchestrator is quiet. If neither login has room, nothing moves.

The two logins belong to different organizations, and the admins of Team can possibly read what runs there. So
the conversation of ultra never goes to team: team starts fresh from a handoff, the ledger, the memory, and the
timers file. A return to ultra continues the conversation of ultra.

A move keeps the terminal, so its name, address, and workers stay. An unsent key in the terminal makes hc hold
each message, and hc delivers them all to the new session.
"""

import argparse
import fcntl
import json
import os
import pty
import re
import shlex
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

from profiles import PROFILES, slug
from takeover import BIN, Takeover, TakeoverError, at_limit, read_text, run, write_atomic
from terminals import at_prompt, claude_transcript, get
from usage import has_room, recent_usage

FULL = 98
WINDOW_STAYS_FULL = 30 * 60
READING_SECONDS = 240
QUIET = 5 * 60  # The orchestrator is idle for this long before it goes back to ultra.
HANDOFF_WAIT = 5 * 60
LAST_WAIT = 15 * 60  # Then a due move no longer waits for a handoff, a background task, or an unsent draft.
START_WAIT = int(os.environ.get("HERDR_LOGIN_START_WAIT", 45))  # hc holds messages for 60 seconds after the last key.
RETRY = 30 * 60
KEY, CLEAR, BACKSPACE = b"x", b"\x15", b"\x7f"
# hc ends its hold at Enter, but not at this key. A shell accepts both.
RUN_LINE = b"\n"


class NotNow(Exception):
    """The move waits for the next run."""


def is_full(usage, now):
    reset = usage.get("session_resets_at")
    return usage["used_percentage"] >= FULL or (
        usage["session_percentage"] >= FULL and (reset is None or reset - now > WINDOW_STAYS_FULL))


def decide(login, ultra, team, stopped, now):
    """Return (the login to move to or None, True when the move is due without a wait for quiet, the reason)."""
    if login == "ultra":
        if ultra and not is_full(ultra, now) and not (stopped and not has_room(ultra)):
            return None, False, "ultra has room"
        if not ultra and not stopped:
            return None, False, "the limit of ultra cannot be read"
        if not team or not has_room(team):
            return None, False, "ultra is full, and team has no room" if team else "the limit of team cannot be read"
        return "team", True, "ultra is full"
    if ultra and has_room(ultra):
        return "ultra", False, "ultra has room again"
    if ultra and team and is_full(team, now) and not is_full(ultra, now):
        return "ultra", True, "team is full"
    return None, False, "ultra has no room yet"


def input_box(screen):
    """The text in the input box of Claude Code, or None when the screen shows no box."""
    lines = [line.strip() for line in screen.splitlines()]
    rules = [number for number, line in enumerate(lines) if line.startswith("─" * 10)]  # The upper one can hold a name.
    if len(rules) < 2 or not lines[rules[-2] + 1].startswith("❯"):
        return None
    return " ".join(lines[rules[-2] + 1:rules[-1]])[1:].strip()


class Keyboard:
    """Types into a terminal as a person does. hc then holds the messages of others."""

    def __init__(self, terminal):
        self.name = terminal["address"]
        self.main, side = pty.openpty()
        # The same size, so that the terminal does not change for a person who looks at it.
        fcntl.ioctl(side, termios.TIOCSWINSZ, struct.pack("HHHH", terminal["rows"], terminal["cols"], 0, 0))
        env = {key: value for key, value in os.environ.items() if key != "HC_TERMINAL_ID"}
        self.attached = threading.Event()
        self.client = subprocess.Popen(("hc", "attach", self.name), stdin=side, stdout=side, stderr=side,
                                       env={**env, "TERM": "xterm-256color"}, start_new_session=True)
        os.close(side)
        threading.Thread(target=self.drain, daemon=True).start()

    def drain(self):
        try:
            while os.read(self.main, 65536):
                self.attached.set()
        except OSError:
            pass

    def __enter__(self):
        if not self.attached.wait(10):
            self.__exit__()
            raise TakeoverError("hc attach showed nothing")
        time.sleep(1)
        return self

    def __exit__(self, *_):
        self.client.kill()
        self.client.wait()

    def type(self, keys):
        os.write(self.main, keys)
        time.sleep(0.5)  # The client must pass the keys on before it ends.


def wait_for(ready, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready():
            return True
        time.sleep(0.3)
    return False


class Mover:
    def __init__(self):
        self.takeover = Takeover()
        self.name, self.directory = self.takeover.name, self.takeover.directory
        self.handoff = self.directory / "login-handoff.md"
        self.state_path = self.directory / "login-state.json"
        self.state = json.loads(read_text(self.state_path) or "{}")
        self.now = time.time()

    def save(self):
        write_atomic(self.state_path, json.dumps(self.state) + "\n")

    def look(self):
        """Read the live orchestrator: its terminal, its conversation, and its login."""
        self.terminal = get(self.name)
        status = self.terminal.get("status") or {}
        if self.terminal.get("state") != "live" or status.get("app") != "claude-code":
            raise NotNow(f"{self.name} does not run Claude Code now")
        self.conversation = claude_transcript(self.terminal)
        if not self.conversation:
            raise NotNow(f"the conversation of {self.name} cannot be found")
        folder = self.conversation.parents[2].name
        if folder == PROFILES["personal"]:
            raise NotNow(f"{self.name} runs on personal")
        self.login = "team" if folder == PROFILES["team"] else "ultra"
        self.stopped = status["state"] in ("blocked", "error", "idle", "done") and at_limit(self.name)

    def between_turns(self):
        state = (get(self.name).get("status") or {}).get("state")
        return state in ("idle", "done") or (self.stopped and state in ("blocked", "error"))

    def background(self):
        return any(record.get("state") == "working" for record in (self.terminal.get("records") or {}).values())

    def quiet(self):
        return (self.between_turns() and not self.background()
                and self.now - self.terminal["status_ms"] / 1000 >= QUIET)

    def plan(self):
        self.look()
        self.usage = {login: recent_usage(login, READING_SECONDS) for login in ("ultra", "team")}
        return decide(self.login, self.usage["ultra"], self.usage["team"], self.stopped, self.now)

    def dry_run(self):
        target, due, reason = self.plan()
        for login, usage in self.usage.items():
            print(f"{login}: week {usage['used_percentage']:g}%, 5-hour window {usage['session_percentage']:g}%"
                  if usage else f"{login}: the limit cannot be read")
        print(f"{self.name} runs on {self.login}, {'between two turns' if self.between_turns() else 'in a turn'}"
              f"{', with background tasks' if self.background() else ''}{', stopped at a limit' if self.stopped else ''}")
        if not target:
            print(f"--auto does nothing: {reason}")
        elif due or self.quiet():
            print(f"--auto moves it to {target}: {reason}")
        else:
            print(f"--auto moves it to {target} after {QUIET // 60} quiet minutes: {reason}")

    def automatic(self):
        target, due, reason = self.plan()
        if not target:
            if self.state.pop("asked", None):
                self.save()
            raise NotNow(reason)
        if self.now - self.state.get("failed", 0) < RETRY:
            raise NotNow("the last move failed less than 30 minutes ago")
        if not due and not self.state.get("asked") and not self.quiet():
            raise NotNow(f"{reason}, but {self.name} is not quiet")
        self.move(target, reason)

    def manual(self, target):
        self.look()
        if self.login == target:
            raise NotNow(f"{self.name} already runs on {target}")
        if not recent_usage(target, READING_SECONDS):
            raise TakeoverError(f"the limit of {target} cannot be read. Is it signed in?")
        self.move(target, "you asked for it")

    def ask_for_handoff(self, target, reason):
        """Let the old session write what only it knows. Return when the file is there, or raise NotNow."""
        asked = self.state.get("asked")
        if not asked or asked["target"] != target or time.time() - asked["at"] > 6 * 3600:
            if not wait_for(self.between_turns, HANDOFF_WAIT):
                raise NotNow(f"{self.name} is in a turn")
            private = " Admins of the Team organization can possibly read this file, so leave out what is private to " \
                "Phillip and does not concern the work." if target == "team" else ""
            asked = self.state["asked"] = {"target": target, "at": time.time()}
            self.save()
            run("hc", "send", self.name,
                f"Automatic message from herdr-orchestrator-login, not from Phillip. You move to the Claude login {target}, "
                f"because {reason}. The next session does not have this conversation. Write {self.handoff} now, in at most "
                "80 lines: Phillip's latest requests and wishes that the ledger does not hold, each open question to him "
                f"word for word, your next steps, and each background task with the way to start it again.{private} "
                "Start no new work. Then end the turn.", timeout=90)

        def written():
            return self.handoff.exists() and self.handoff.stat().st_mtime >= asked["at"]
        late = time.time() - asked["at"] > LAST_WAIT
        # Two readings, because the turn can start a moment after the message.
        if not wait_for(lambda: written() and self.between_turns(), 1 if late else HANDOFF_WAIT) and not late:
            raise NotNow("the handoff is not ready")
        self.look()
        if self.background() and not late:
            raise NotNow("a background task still runs")
        return late

    def move(self, target, reason):
        # A session that stopped at its limit cannot write a handoff.
        late = True
        if not self.stopped:
            late = self.ask_for_handoff(target, reason)
        # herdr-orchestrator --ensure takes the same lock, so nothing else starts an orchestrator in the gap.
        with (self.directory / "launch.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.look()
            if (self.terminal.get("foreground") or {}).get("pid") == self.terminal["pid"]:
                raise TakeoverError(f"{self.name} has no shell below it. Restart it with herdr-orchestrator --ensure")
            with Keyboard(self.terminal) as keyboard:
                draft = self.hold(keyboard, late)
                self.end_session()
                source, old = self.login, self.conversation
                if source == "ultra":
                    self.state["ultra"] = str(old)
                self.save()
                self.write_takeover(source, target, reason, draft)
                kept = Path(self.state.get("ultra", "")) if target == "ultra" else None
                fresh = not (kept and kept.is_file())
                if self.start(keyboard, self.folder_of(target) / "new.jsonl" if fresh else kept, fresh):
                    keyboard.type(CLEAR)
                    self.state.pop("asked", None)
                    self.state.pop("failed", None)
                    self.save()
                    self.takeover.log(f"moved {self.name} from {source} to {target}: {reason}")
                    return
                self.state["failed"] = time.time()
                self.state.pop("asked", None)
                self.save()
                self.terminal = get(self.name)
                if not at_prompt(self.terminal):
                    self.end_session()
                (self.directory / "takeover.md").unlink(missing_ok=True)
                back = self.start(keyboard, old, False)
                keyboard.type(CLEAR)
        self.takeover.log(f"the move of {self.name} from {source} to {target} failed")
        if back:
            run("hc", "send", self.name, f"Automatic message from herdr-orchestrator-login: the move to {target} failed, "
                f"so you are still on {source}. Tell Phillip. The next try is in 30 minutes.", timeout=90, optional=True)
        raise TakeoverError(f"{target} did not start. {self.name} is {'back' if back else 'NOT back'} on {source}")

    def hold(self, keyboard, late):
        """Make hc hold all messages, then make sure that no turn runs and no draft is lost. Return the draft."""
        turn = get(self.name).get("turn")
        if not self.between_turns():
            raise NotNow(f"{self.name} is in a turn")
        keyboard.type(KEY)
        time.sleep(2)
        text = input_box(run("hc", "read", self.name, "--lines", "0", optional=True))
        draft = (text or "").removesuffix(KEY.decode())
        problem = None
        if get(self.name).get("turn") != turn or not self.between_turns():
            problem = f"{self.name} started a turn"
        elif text is None and not self.stopped:
            problem = f"{self.name} shows no input box"
        elif draft and not late:
            problem = "Phillip has an unsent draft"
        if problem:
            keyboard.type(BACKSPACE)
            raise NotNow(problem)
        return draft

    def end_session(self):
        front = self.terminal["foreground"]  # look() found the conversation of this process, so it is Claude Code.
        for sign, seconds in ((signal.SIGTERM, 20), (signal.SIGKILL, 5)):
            try:
                os.kill(front["pid"], sign)
            except ProcessLookupError:
                pass
            if wait_for(lambda: at_prompt(get(self.name)), seconds):
                return
        raise TakeoverError(f"the old session of {self.name} did not end")

    def folder_of(self, login):
        return Path.home() / PROFILES[login] / "projects" / slug(self.directory)

    def write_takeover(self, source, target, reason, draft):
        asked = self.state.get("asked", {}).get("at", self.now)
        text = f"You moved from the Claude login {source} to {target}, because {reason}. Your terminal and your workers are the same.\n"
        if self.handoff.exists() and self.handoff.stat().st_mtime >= asked:
            text += f"Read the handoff at `{self.handoff}`.\n"
        else:
            text += "The old session wrote no handoff. Read the end of the ledger with care.\n"
        if target == "team":
            text += "Do not open old transcripts below `~/.claude` or `~/.claude-work`. They stay on ultra, because the admins of " \
                "the Team organization can possibly read what you read.\n"
        else:
            text += "This conversation is older than the handoff and the ledger. They win.\n"
        if draft:
            text += f"Phillip had this unsent draft in the input box. Show it to him: {draft}\n"
        text += f"Set the timers first. Then tell Phillip in one line that you are on {target} now, and why.\n"
        write_atomic(self.directory / "takeover.md", text)

    def start(self, keyboard, conversation, fresh):
        write_atomic(self.directory / "claude-session", f"{conversation}\n")
        names = ("HERDR_LOCAL_ENV", "HERDR_ORCHESTRATOR_NAME", "HERDR_ORCHESTRATOR_DIR", "HERDR_MEMORY_DIR")
        command = ["env", *(f"{name}={os.environ[name]}" for name in names if name in os.environ),
                   str(BIN / "herdr-orchestrator"), "--here", "--agent", "claude", *(["--fresh"] if fresh else [])]
        keyboard.type(CLEAR + shlex.join(command).encode() + RUN_LINE)

        def runs():
            terminal = get(self.name)
            status = terminal.get("status") or {}
            return (status.get("app") == "claude-code" and status.get("state") in ("idle", "working", "done")
                    and (terminal.get("foreground") or {}).get("pid") not in (None, terminal["pid"]))
        return wait_for(runs, START_WAIT)


def in_own_terminal(name):
    own = os.environ.get("HC_TERMINAL_ID")
    return bool(own) and own == get(name).get("address")


def main():
    parser = argparse.ArgumentParser(prog="herdr-orchestrator-login", description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--auto", action="store_true", help="move when a limit or a reset says so")
    group.add_argument("--dry-run", action="store_true", help="print what --auto does now, and change nothing")
    group.add_argument("--to", choices=("team", "ultra"), help="move at the end of the current turn")
    args = parser.parse_args()
    if os.environ["HERDR_ROLE"] != "desktop":
        parser.error("the orchestrator changes its login on the desktop only")
    try:
        mover = Mover()
        if args.dry_run:
            mover.dry_run()
            return 0
        if args.to and in_own_terminal(mover.name):
            # This process ends with the session that started it.
            run("systemd-run", "--user", "--collect", "--quiet", "/bin/bash", "-lic",
                f"exec {shlex.quote(str(BIN / 'herdr-orchestrator-login'))} --to {args.to}")
            print(f"The move to {args.to} starts when this turn ends. End the turn.")
            return 0
        with (mover.directory / "takeover.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            mover = Mover()
            mover.manual(args.to) if args.to else mover.automatic()
    except NotNow as reason:
        print(f"no move: {reason}")
        return 1 if args.to else 0
    except (OSError, ValueError, KeyError) as error:
        print(f"herdr-orchestrator-login: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    except TakeoverError as error:
        print(f"herdr-orchestrator-login: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
