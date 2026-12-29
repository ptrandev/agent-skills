"""Compare this machine with the Herdr setup in this repository. bin/herdr-doctor starts it.

Each line is a state and a fact:
  ok         as the repository says
  MISSING    a step of herdr/SETUP.md is not done
  DIFFERENT  it exists, but not as the repository says
  PHILLIP    only Phillip can do it: a login or a decision
  note       a fact that needs no action
The exit code is 1 when a line says MISSING, DIFFERENT, or PHILLIP.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from profiles import FOLDERS, PROFILES, WORK, name_of

HOME = Path.home()
HERDR = Path(__file__).resolve().parents[1]
REPO = HERDR.parent
CONFIG = HOME / ".config/herdr-core"
ORCHESTRATOR = HOME / ".herdr/orchestrator"
ROLE = os.environ.get("HERDR_ROLE", "laptop")
PEER = os.environ.get("HERDR_PEER", "")
UNITS = ("herdr-core.service", "herdr-orchestrator.service", "herdr-orchestrator.timer", "herdr-takeover.timer",
         "herdr-orchestrator-login.timer", "herdr-backup.timer")
BAD = ("MISSING", "DIFFERENT", "PHILLIP")
CRON = re.compile(r"^[\d*/,-]+( [\d*/,-]+){4}$")


def run(*command, timeout=40, env=None):
    """The exit code and output of a command. A command that does not exist gives 127."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", timeout=timeout, env={**os.environ, **(env or {})})
        return done.returncode, done.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)


def version(command):
    match = re.search(r"\d+\.\d+[\w.-]*", run(command, "--version")[1])
    return match[0] if match else "?"


def programs():
    names = ["git", "gh", "gitleaks", "jq", "rg", "node", "npm", "python3", "claude", "codex", "hc"]
    names += ["herdr-app", "ffmpeg"] if ROLE == "laptop" else ["flock", "rsync", "docker", "earlyoom"]
    for name in names:
        if shutil.which(name):
            yield "ok", name
        else:
            yield "MISSING", f"program {name}: run herdr/install-tools {ROLE}"


def other_checkout(source, actual):
    """The other checkout of this repository that a link points to, or None."""
    part = str(source.relative_to(REPO)) if source.is_relative_to(REPO) else None
    return str(actual)[:-len(part) - 1] if part and str(actual).endswith("/" + part) else None


def grouped(lines):
    """One line for all links that point to the same other checkout."""
    counts = {}
    for state, fact in lines:
        if state == "OTHER":
            counts[fact] = counts.get(fact, 0) + 1
        else:
            yield state, fact
    for checkout, count in counts.items():
        yield "DIFFERENT", f"{count} links point to the checkout {checkout}, not to {REPO}"


def linked(source, target, fix):
    if not target.exists():
        return "MISSING", f"{target}: run {fix}"
    checkout = other_checkout(source, target.resolve())
    if checkout and checkout != str(REPO):
        return "OTHER", checkout
    if target.resolve() != source.resolve():
        return "DIFFERENT", f"{target} is not {source}: {'a link to ' + str(target.resolve()) if target.is_symlink() else 'a real file'}"
    return "ok", str(target)


def links():
    return grouped(link_states())


def link_states():
    fix = f"herdr/install {ROLE}"
    pairs = [(path, HOME / ".local/bin" / path.name) for path in sorted((HERDR / "bin").iterdir())]
    pairs.append((HERDR / "worker.md", CONFIG / "worker.md"))
    for name in (path.name for path in sorted((REPO / "global").glob("*.md"))):
        pairs += [(REPO / "global" / name, HOME / profile / name) for profile in FOLDERS]
    pairs.append((REPO / "global/CLAUDE.md", HOME / ".codex/AGENTS.md"))
    pairs += [(HOME / ".claude/skills", HOME / folder / "skills") for folder in PROFILES.values()]
    if ROLE == "laptop":
        app = HOME / ".config/herdr-app"
        pairs += [(mod, app / "mods" / mod.name) for mod in sorted((HERDR / "app-mods").iterdir()) if mod.is_dir()]
        pairs += [(layout, app / "layouts" / layout.name) for layout in sorted((HERDR / "app-layouts").glob("*.json"))]
    else:
        pairs.append((HERDR / "bin/herdr-heavy", HOME / ".herdr/heavy.sh"))
        pairs += [(unit, HOME / ".config/systemd/user" / unit.name) for unit in sorted((HERDR / "systemd").iterdir())]
    for source, target in pairs:
        yield linked(source, target, fix)


def settings():
    return grouped(setting_states())


def setting_states():
    """Skill links and the shared settings of both agents, as scripts/link-skills sees them."""
    code, output = run(str(REPO / "scripts/link-skills"), "--scope", "user", "--dry-run")
    for line in output.splitlines():
        kind, _, rest = line.partition(" ")
        rest = rest.strip()
        if kind == "ok":
            yield "ok", rest
        elif kind == "link":
            yield "MISSING", f"skill link {rest}: run herdr/install {ROLE}"
        elif kind == "write":
            yield "DIFFERENT", f"{line}: run herdr/install {ROLE}"
        else:
            words = line.split(" points to ")
            path = Path(words[-1])
            checkout = other_checkout(REPO / "skills" / path.name, path) if len(words) == 2 else None
            yield ("OTHER", checkout) if checkout else ("DIFFERENT", line)
    for host, folder in (("Claude", HOME / ".claude/skills"), ("Codex", HOME / ".agents/skills")):
        for link in sorted(folder.iterdir()) if folder.is_dir() else []:
            if link.is_symlink() and not link.exists():
                yield "DIFFERENT", f"{host} skill {link.name} is a broken link"


def machine():
    if not (CONFIG / "local.env").exists():
        yield "MISSING", f"{CONFIG}/local.env: run herdr/install {ROLE}"
    for name in ("HERDR_PEER", "HERDR_SELF_ON_PEER", "HERDR_BROWSER", "HERDR_PEER_BROWSER"):
        yield ("ok", name) if os.environ.get(name) else ("MISSING", f"{name} in {CONFIG}/local.env")
    root = Path(os.environ["HERDR_GIT_ROOT"])
    yield ("ok", f"clones in {root}") if root.is_dir() else ("MISSING", f"folder {root}: HERDR_GIT_ROOT names it")
    for name in ("user.name", "user.email"):
        yield ("ok", f"git {name}") if run("git", "config", "--global", name)[1] else ("PHILLIP", f"git config --global {name}")
    if run("git", "config", "--global", "--get-urlmatch", "credential.helper", "https://github.com")[1].endswith("gh auth git-credential"):
        yield "ok", "git uses the gh login"
    else:
        yield "DIFFERENT", "git does not use the gh login: run gh auth setup-git after gh auth login"


def services():
    if ROLE == "laptop":
        for plist in sorted((HOME / "Library/LaunchAgents").glob("local.herdr.*.plist")):
            yield "note", f"launchd job {plist.stem} is not in the repository"
        return
    if run("systemctl", "--user", "show-environment")[0]:
        yield "MISSING", "systemd user session: turn on systemd (SETUP.md, step 1)"
        return
    for unit in UNITS:
        enabled = run("systemctl", "--user", "is-enabled", unit)[1]
        active = run("systemctl", "--user", "is-active", unit)[1]
        good = enabled == "enabled" and (active == "active" or unit == "herdr-orchestrator.service")
        yield ("ok" if good else "MISSING"), f"{unit} is {enabled} and {active}" + ("" if good else ": see SETUP.md, step 6")
        for dropin in sorted((HOME / f".config/systemd/user/{unit}.d").glob("*.conf")):
            yield "DIFFERENT", f"{dropin} changes {unit} on this machine only"
    fix = "run herdr/install-tools desktop"
    active = run("systemctl", "is-active", "earlyoom")[1]
    yield ("ok" if active == "active" else "MISSING"), f"earlyoom is {active}" + ("" if active == "active" else f": {fix}")
    settings_file = Path("/etc/default/earlyoom")
    same = settings_file.exists() and settings_file.read_bytes() == (HERDR / "earlyoom.default").read_bytes()
    yield ("ok", str(settings_file)) if same else ("DIFFERENT", f"{settings_file} is not herdr/earlyoom.default: {fix}")
    linger = run("loginctl", "show-user", os.environ.get("USER") or HOME.name, "--property=Linger")[1]
    yield ("ok", "linger") if linger == "Linger=yes" else ("MISSING", "linger: run herdr/install-tools desktop")
    powershell = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
    if powershell.exists():
        script = run("wslpath", "-w", str(HERDR / "windows-setup.ps1"))[1]
        code, output = run(str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script)
        for line in output.replace("\r", "").splitlines():
            state, _, fact = line.partition(" ")
            if state == "ok" or state in BAD:
                yield state, f"Windows: {fact.strip()}"
        if code == 127:
            yield "DIFFERENT", f"Windows gave no answer: {output}"


def logins():
    default = os.environ.get("HERDR_WORKER_PROFILE", "auto")
    if default == "auto" or name_of(default) in WORK:
        yield "ok", f"new workers use the Claude login: {default}"
    else:
        yield "DIFFERENT", f"HERDR_WORKER_PROFILE={default} in local.env: use auto, team, or ultra"
    transcript = ORCHESTRATOR / "claude-session"
    if ROLE == "desktop" and transcript.exists():
        folder = Path(transcript.read_text().strip()).parents[2]
        if folder.parent == HOME and folder.name in FOLDERS:
            yield "ok", f"the last orchestrator conversation is in ~/{folder.name}"
        else:
            yield "DIFFERENT", f"{transcript} names no Claude login folder"
    for name, profile in PROFILES.items():
        code, output = run("claude", "auth", "status", env={"CLAUDE_CONFIG_DIR": str(HOME / profile)})
        try:
            status = json.loads(output)
        except ValueError:
            status = {}
        if status.get("loggedIn"):
            yield "ok", f"Claude login {name} ({status.get('subscriptionType')}) in ~/{profile}, until {str(status.get('loginExpiresAt', '?'))[:10]}"
        elif name in WORK:
            yield "PHILLIP", f"Claude login {name}: CLAUDE_CONFIG_DIR=~/{profile} claude, then /login"
        else:
            yield "note", f"no Claude login {name}. If you want it: CLAUDE_CONFIG_DIR=~/{profile} claude, then /login"
    yield ("ok", "Codex login") if run("codex", "login", "status")[0] == 0 else ("PHILLIP", "Codex login: codex login")
    yield ("ok", "GitHub login") if run("gh", "auth", "status")[0] == 0 else ("PHILLIP", "GitHub login: gh auth login")


def connection():
    if not PEER:
        return
    code, output = run("hc", "machine", "ls", "--json")
    try:
        states = {row["name"]: row["state"] for row in json.loads(output)["machines"]}
    except (ValueError, KeyError, TypeError):
        states = {}
    if PEER not in states:
        yield "MISSING", f"machine {PEER} in hc machine ls: see SETUP.md, step 4"
    else:
        yield ("ok" if states[PEER] == "connected" else "DIFFERENT"), f"machine {PEER} is {states[PEER]}"


def timer_problems(text):
    """The wrong lines of an orchestrator timers.md. skills/orchestrator/references/timers.md owns the format."""
    problems, names = [], set()
    rows = [line for line in text.splitlines() if line.strip()]
    head = "| name | when | repeat | to | prompt |"
    if head not in rows:
        return [f"the header line `{head}` is missing"]
    for line in rows[rows.index(head) + 2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 5 or not all(cells):
            problems.append(f"not a row of 5 cells: {line[:60]}")
            continue
        name, when, repeat, _, _ = cells
        if name in names:
            problems.append(f"{name}: the name is used twice")
        names.add(name)
        if repeat == "no":
            try:
                datetime.strptime(when, "%Y-%m-%d %H:%M")
            except ValueError:
                problems.append(f"{name}: `when` must be YYYY-MM-DD HH:MM")
        elif repeat != "yes":
            problems.append(f"{name}: `repeat` must be yes or no")
        elif not CRON.match(when):
            problems.append(f"{name}: `when` must have 5 cron fields")
    return problems


def private():
    ledger, timers = ORCHESTRATOR / "ledger.md", ORCHESTRATOR / "timers.md"
    memory = Path(os.environ.get("HERDR_MEMORY_DIR") or
                  HOME / ".claude-work/projects" / re.sub(r"[/.]", "-", str(ORCHESTRATOR)) / "memory")
    yield ("ok", "ledger") if ledger.exists() else ("MISSING", f"{ledger}: see SETUP.md, step 5")
    yield ("ok", "memory") if (memory / "MEMORY.md").exists() else ("MISSING", f"{memory}/MEMORY.md: see SETUP.md, step 5")
    if timers.exists():
        problems = timer_problems(timers.read_text())
        yield from (("DIFFERENT", f"timers.md: {problem}") for problem in problems)
        if not problems:
            yield "ok", "timers.md"
    else:
        yield "MISSING", f"{timers}: skills/orchestrator/references/timers.md owns the format"
    rubric, logins = "phillip/RUBRIC.private.md", "ui-walkthrough/dev-credentials.md"
    yield ("ok", rubric) if (REPO / "skills" / rubric).exists() else ("MISSING", f"skills/{rubric}: see SETUP.md, step 5")
    if not (REPO / "skills" / logins).exists():
        yield "note", f"no skills/{logins}. Only UI checks with a real dev login need it"
    if ROLE == "desktop":
        yield backup_state(os.environ.get("HERDR_BACKUP_REPO"), time.time())


def backup_state(repo, now):
    if not repo:
        return "MISSING", "HERDR_BACKUP_REPO in local.env: see SETUP.md, step 5"
    path = HOME / ".herdr/backup-state.json"
    state = json.loads(path.read_text()) if path.exists() else {}
    if not state.get("last_success"):
        return "MISSING", "no backup yet: run systemctl --user start herdr-backup.service"
    hours = int((now - state["last_success"]) / 3600)
    good = hours < 50 and not state["failures"]
    return ("ok" if good else "DIFFERENT"), f"last backup {hours} hours ago, {state['failures']} failures since then"


GROUPS = {"Programs": programs, "Links": links, "Settings": settings, "Machine": machine, "Services": services,
          "Logins": logins, "Connection": connection, "Private parts": private}


def report():
    with ThreadPoolExecutor() as pool:
        return dict(zip(GROUPS, pool.map(lambda check: [list(line) for line in check()], GROUPS.values())))


def facts():
    """What must or can differ between the two machines. Names and versions only, no private values."""
    commit = run("git", "-C", str(REPO), "rev-parse", "--short", "HEAD")[1]
    dirty = bool(run("git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no")[1])
    found = {"agent-skills commit": commit + (" with local changes" if dirty else "")}
    with ThreadPoolExecutor() as pool:
        names = ("hc", "claude", "codex", "node")
        found.update(zip((f"{name} version" for name in names), pool.map(version, names)))
    found["login of new workers"] = os.environ.get("HERDR_WORKER_PROFILE", "auto")
    path = HOME / ".claude-work/settings.json"
    for key, value in (json.loads(path.read_text()) if path.exists() else {}).items():
        if key == "skillOverrides":
            value = f"{len(value)} skills"
        found[f"Claude setting {key}"] = value if isinstance(value, (str, int, bool)) else "set"
    skills = HOME / ".claude/skills"
    found["skills"] = sorted(path.name for path in skills.iterdir() if not path.name.startswith(".")) if skills.is_dir() else []
    return found


def differences(mine, theirs):
    for key in sorted({*mine, *theirs}):
        here, there = mine.get(key, "not set"), theirs.get(key, "not set")
        if here == there:
            continue
        if key == "skills":
            only_here, only_there = sorted({*here} - {*there}), sorted({*there} - {*here})
            for place, names in (("here", only_here), (f"on {PEER}", only_there)):
                if names:
                    yield "note", f"skills only {place}: {' '.join(names)}"
        else:
            yield ("DIFFERENT" if "commit" in key else "note"), f"{key}: {here} here, {there} on {PEER}"


def show(title, groups, verbose):
    counts = {}
    print(f"# {title}")
    for group, lines in groups.items():
        for state, fact in lines:
            counts[state] = counts.get(state, 0) + 1
        shown = [line for line in lines if verbose or line[0] != "ok"]
        print(f"{group}: {sum(line[0] == 'ok' for line in lines)} ok")
        for state, fact in shown:
            print(f"  {state:9} {fact}")
    print("Total: " + ", ".join(f"{count} {state}" for state, count in sorted(counts.items(), key=lambda item: item[0] != "ok")) + "\n")
    return any(state in BAD for state in counts)


def main():
    args = set(sys.argv[1:])
    if args - {"--peer", "--json", "--verbose"}:
        sys.exit("usage: herdr-doctor [--peer] [--verbose] [--json]")
    if "--json" in args:
        print(json.dumps({"report": report(), "facts": facts()}))
        return
    bad = show(f"This machine ({ROLE})", report(), "--verbose" in args)
    if "--peer" in args:
        if not PEER:
            sys.exit("herdr-doctor: set HERDR_PEER in local.env")
        code, output = run("hc", "exec", "--on", PEER, "--timeout", "90", "bash -lc '~/.local/bin/herdr-doctor --json'", timeout=100)
        try:
            other = json.loads(output[output.index('{"report"'):])
        except ValueError:
            sys.exit(f"herdr-doctor: {PEER} gave no report: {output[-300:]}")
        bad |= show(f"The other machine ({PEER})", other["report"], "--verbose" in args)
        bad |= show("Differences", {"Between the machines": list(differences(facts(), other["facts"]))}, True)
    sys.exit(bad)


if __name__ == "__main__":
    main()
