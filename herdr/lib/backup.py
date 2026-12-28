"""The daily backup of the private parts to a private GitHub repository, and the way back.

HERDR_BACKUP_REPO in local.env names the repository. The clone in ~/.herdr/backup is generated: each run
writes it again from the originals. In the copy, a mark replaces each phone number, email address, server
address, and test code. The originals stay as they are. A push happens only when the check finds nothing.
~/.config/herdr-core/backup-leave-out names what no pattern can recognize, one entry per line:
    file orchestrator/briefs/name.md     the file stays out
    text some exact words                [left out] replaces them in each file
"""

import fcntl
import ipaddress
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HOME = Path.home()
CLONE = HOME / ".herdr/backup"
STATE = HOME / ".herdr/backup-state.json"
LEAVE_OUT = HOME / ".config/herdr-core/backup-leave-out"
LEDGER = HOME / ".herdr/orchestrator/ledger.md"
# The only parts that leave this machine. Reports, logins, and .env files never do.
PARTS = ("memory", "orchestrator", "rubric", "config")
NOT_IN_BACKUP = {"orchestrator/ledger-history.md", "config/herdr-core/private-paths"}
BRANCH = "main"

EMAIL = re.compile(r"[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
IP = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.]*\d)")
HOST_IP = re.compile(r"\bip-\d{1,3}(?:-\d{1,3}){3}\b")
# A bare number of 10 digits is a phone number, unless the word before it says that GitHub made it.
PHONE = re.compile(
    r"(?<![\w.])\+\d[\d ().-]{7,}\d"
    r"|(?<![\w.])(?:1[ .-]?)?(?:\([2-9]\d{2}\) ?|[2-9]\d{2}[ .-])\d{3}[ .-]?\d{4}(?![\w-])"
    r"|(?<![\w.-])(?<!comment )(?<!comments )(?<!run )(?<!job )1?[2-9]\d{2}[2-9]\d{6}(?![\w-])")
CODE = re.compile(r"(?i)\b(code:? )\d{6}\b")
LAST_DIGITS = re.compile(r"(?i)\b((?:phone|number)[^.\n]{0,20} (?:ends|ending) (?:with|in) )\d{3,4}\b")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")
URL_LOGIN = re.compile(r"://[^/\s:@]+:[^/\s@]+@")


class BackupError(Exception):
    pass


def run(*command, **options):
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, **options)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BackupError(f"{command[0]} did not run: {type(error).__name__}") from None
    if done.returncode:
        raise BackupError(f"{command[0]} failed: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout


def git(*args):
    # The login of gh, for this command only. The Git settings of the machine stay as they are.
    helper = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")
    return run("git", "-C", str(CLONE), *helper, *args, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def is_public_ip(text):
    try:
        return not ipaddress.ip_address(text).is_loopback and text != "0.0.0.0"
    except ValueError:
        return False


def mask_email(match):
    # Leave a login in a URL as it is, so that the check stops the push.
    return match[0] if re.search(r"://[^/\s@]*:[^/\s@]*$", match.string[:match.start()][-200:]) else "[email]"


def mask(text):
    text = HOST_IP.sub("[ip]", EMAIL.sub(mask_email, text))
    text = IP.sub(lambda match: "[ip]" if is_public_ip(match[0]) else match[0], text)
    text = LAST_DIGITS.sub(r"\1[phone]", PHONE.sub("[phone]", text))
    return CODE.sub(r"\1[code]", text)


def leave_out():
    """The files and the texts that the private list names."""
    entries = [line.partition(" ") for line in LEAVE_OUT.read_text().splitlines()] if LEAVE_OUT.exists() else []
    wrong = [kind for kind, _, value in entries if kind and not kind.startswith("#") and (kind not in ("file", "text") or not value.strip())]
    if wrong:
        raise BackupError(f"{LEAVE_OUT} has a line that starts with neither `file` nor `text`")
    named = lambda wanted: [value.strip() for kind, _, value in entries if kind == wanted]
    return set(named("file")), named("text")


def env_values(paths):
    """The values in .env files that are long enough to be a secret."""
    values = set()
    for path in paths:
        for line in path.read_text(errors="replace").splitlines():
            name, separator, value = line.strip().removeprefix("export ").partition("=")
            value = value.split(" #")[0].strip().strip("'\"")
            # NODE_ENV=development is a plain word that notes also use.
            if separator and not name.startswith("#") and not name.endswith("NODE_ENV") and len(value) >= 10:
                values.add(value)
    return values


def problems(folder, secrets):
    """Each reason not to push this folder, as file:line and rule. It never contains the value."""
    found = []
    for path in sorted(path for path in folder.rglob("*") if ".git" not in path.relative_to(folder).parts):
        name = path.relative_to(folder)
        if path.is_symlink():
            found.append(f"{name}: a link")
            continue
        if not path.is_file():
            continue
        if mask(str(name)) != str(name):
            found.append("a file name with a phone number or an address")
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            found.append(f"{name}: not a text file")
            continue
        for number, line in enumerate(text.splitlines(), 1):
            rules = {
                "phone number, address, or code": mask(line) != line,
                "private key": PRIVATE_KEY.search(line),
                "login in a URL": URL_LOGIN.search(line),
                "value of a .env file": any(secret in line for secret in secrets),
            }
            found += [f"{name}:{number}: {rule}" for rule, hit in rules.items() if hit]
    report = folder.parent / "backup-gitleaks.json"
    report.unlink(missing_ok=True)
    try:
        run("gitleaks", "dir", str(folder), "--no-banner", "--redact", "--exit-code", "0",
            "--report-format", "json", "--report-path", str(report))
        for leak in json.loads(report.read_text()):
            found.append(f"{Path(leak['File']).relative_to(folder)}:{leak['StartLine']}: {leak['RuleID']}")
    except (OSError, ValueError) as error:
        raise BackupError(f"gitleaks gave no report: {type(error).__name__}") from None
    finally:
        report.unlink(missing_ok=True)
    return found


def require_private(repo):
    if run("gh", "api", f"repos/{repo}", "--jq", ".visibility").strip() != "private":
        raise BackupError(f"{repo} is NOT private. Nothing was pushed. Phillip must look at it now")


def clone(repo):
    if not (CLONE / ".git").is_dir():
        CLONE.mkdir(parents=True, exist_ok=True)
        CLONE.chmod(0o700)
        run("git", "init", "-q", "-b", BRANCH, str(CLONE))
        git("remote", "add", "origin", f"https://github.com/{repo}.git")
    git("remote", "set-url", "origin", os.environ.get("HERDR_BACKUP_URL") or f"https://github.com/{repo}.git")
    git("fetch", "-q", "origin")
    if git("branch", "-r", "--list", f"origin/{BRANCH}").strip():
        # A commit that an earlier run did not push goes away, so that no unchecked history leaves.
        git("reset", "-q", "--hard", f"origin/{BRANCH}")
        return True
    return False


def write_copy(parts):
    """Write the masked copy again. Return the number of files."""
    files_out, texts_out = leave_out()
    for old in CLONE.iterdir():
        if old.is_dir() and old.name != ".git":
            shutil.rmtree(old)
    count = 0
    for name, place, files in parts:
        for path in files if name in PARTS else []:
            target = CLONE / name / path.relative_to(place)
            if str(target.relative_to(CLONE)) in NOT_IN_BACKUP | files_out:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            text = path.read_text(errors="replace")
            for words in texts_out:
                text = text.replace(words, "[left out]")
            target.write_text(mask(text))
            count += 1
    return count


def backup(parts, push=True):
    repo = os.environ.get("HERDR_BACKUP_REPO")
    if not repo:
        return "HERDR_BACKUP_REPO is empty in local.env, so there is no backup"
    files = {name: paths for name, _, paths in parts}
    if LEDGER not in files["orchestrator"] or not files["memory"]:
        raise BackupError("the ledger or the memory is missing here, so a backup would empty the copy. Restore first")
    require_private(repo)
    clone(repo)
    count = write_copy(parts)
    secrets = env_values([*files["env"], *files["credentials"], *files["extra"]])
    found = problems(CLONE, secrets)
    if found:
        raise BackupError(f"the check stopped the push, {len(found)} findings: " + ", ".join(found[:5]))
    if not push:
        return f"{count} files are ready in {CLONE}, and the check found nothing. Nothing was pushed"
    git("add", "-A")
    if not git("status", "--porcelain").strip():
        return f"no change in {count} files"
    git("commit", "-q", "-m", f"Backup of {count} files")
    git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    require_private(repo)
    return f"pushed {count} files"


def warn(count, error):
    """Tell the orchestrator. A line in the ledger stays when the message does not arrive."""
    text = f"herdr-private backup failed {count} times in a row: {error}"
    if LEDGER.exists():
        with LEDGER.open("a") as ledger:
            ledger.write(f"- {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {text}\n")
    name = os.environ.get("HERDR_ORCHESTRATOR_NAME", "orchestrator")
    env = {key: value for key, value in os.environ.items() if key != "HC_TERMINAL_ID"}
    try:
        run("hc", "send", name, f"Automatic message from the backup service, not from Phillip: {text}", env=env)
    except BackupError as send_error:
        print(f"herdr-private: no message to {name}: {send_error}")


def scheduled(make_parts):
    """One run of the service. It counts failures in a row, and warns from the second one."""
    CLONE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        try:
            print(backup(make_parts()))
            state = {"failures": 0, "last_success": int(time.time())}
            return 0
        except (BackupError, OSError) as error:
            state["failures"] = state.get("failures", 0) + 1
            print(f"herdr-private: {error}")
            if state["failures"] >= 2:
                warn(state["failures"], error)
            return 1
        finally:
            STATE.write_text(json.dumps(state) + "\n")


def restore(place):
    """Write each file of the backup that is missing here. A file that exists here stays."""
    repo = os.environ.get("HERDR_BACKUP_REPO")
    if not repo:
        raise BackupError("set HERDR_BACKUP_REPO in local.env")
    if not clone(repo):
        raise BackupError(f"{repo} holds no backup")
    counts = {"new": 0, "same": 0, "kept": 0}
    for name in PARTS:
        for source in sorted(path for path in (CLONE / name).rglob("*") if path.is_file()):
            target = place[name] / source.relative_to(CLONE / name)
            text = source.read_text()
            if target.exists():
                state = "same" if mask(target.read_text(errors="replace")) == text else "kept"
                if state == "kept":
                    print(f"kept     {target} (different here)")
            else:
                state = "new"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
                target.chmod(0o700 if target.suffix == ".sh" else 0o600)
            counts[state] += 1
    print(", ".join(f"{count} {state}" for state, count in counts.items()))
