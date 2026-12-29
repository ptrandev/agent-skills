"""Tell a terminal that runs an agent from one that holds only a shell.

hc brings a lost terminal back as a shell when it has no command to resume. Such a terminal is
live, but its agent is gone.

Run as `terminals.py NAME` to print three lines: missing, shell, or busy; the space label; the tab label.
`terminals.py NAME --transcript` prints the transcript path of the Claude Code conversation in the terminal.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from profiles import FOLDERS

AGENTS = ("claude", "codex")
SHELLS = ("bash", "dash", "fish", "sh", "zsh")
SHELL_FLAGS = ("-i", "-l", "-il", "-li", "--login")


def get(target):
    """The terminal as hc describes it, or {} when hc does not have it."""
    try:
        result = subprocess.run(("hc", "get", target, "--json"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, timeout=75, check=True)
    except (OSError, subprocess.SubprocessError):
        return {}
    return json.loads(result.stdout)


def is_shell(argv):
    """True for an interactive shell. False for a shell that runs a command or a script."""
    return bool(argv) and argv[0].rsplit("/", 1)[-1].lstrip("-") in SHELLS and all(
        flag in SHELL_FLAGS for flag in argv[1:])


def lost_agent(terminal):
    """True when a shell replaced the agent, also while the shell runs another program."""
    front = terminal.get("foreground") or {}
    return not terminal.get("status") and is_shell(terminal.get("argv")) and front.get("name") not in AGENTS


def at_prompt(terminal):
    """True when a live local terminal shows an idle shell, with no agent and no other program."""
    front = terminal.get("foreground") or {}
    pid = terminal.get("pid")
    if (terminal.get("state") != "live" or terminal.get("status") or not pid
            or front.get("pid") != pid or not is_shell(front.get("argv"))):
        return False
    # An agent that a person suspended with Ctrl+Z still owns its session.
    suspended = subprocess.run(("pgrep", "-P", str(pid), "-x", "|".join(AGENTS)), stdout=subprocess.DEVNULL)
    return suspended.returncode != 0


def claude_transcript(terminal):
    """The transcript of the Claude Code conversation that runs in a terminal, or None.

    Each profile keeps sessions/<pid>.json. The file of an ended process can have the same pid, so the newest wins.
    """
    pid = (terminal.get("foreground") or {}).get("pid") or terminal.get("pid")
    found = []
    for profile in (Path.home() / folder for folder in FOLDERS):
        try:
            session = json.loads((profile / "sessions" / f"{pid}.json").read_text())
        except (OSError, ValueError):
            continue
        project = re.sub(r"[^a-zA-Z0-9-]", "-", terminal["cwd"])
        path = profile / "projects" / project / f"{session.get('sessionId')}.jsonl"
        if session.get("cwd") == terminal["cwd"] and path.is_file():
            found.append((session.get("startedAt", 0), path))
    return max(found)[1] if found else None


def main():
    name = sys.argv[1]
    terminal = get(name)
    if "--transcript" in sys.argv[2:]:
        print((terminal.get("state") == "live" and claude_transcript(terminal)) or "")
        return
    labels = terminal.get("labels") or {}
    if terminal.get("state") != "live":
        print("missing")
    else:
        print("shell" if at_prompt(terminal) else "busy")
    print(labels.get("herdr.space") or name)
    print(labels.get("herdr.tab") or name + "-main")


if __name__ == "__main__":
    main()
