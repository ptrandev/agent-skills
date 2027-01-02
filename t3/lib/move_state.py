"""What t3-move carries to the other machine: the files of the orchestrator, and the commits and edits of the worktrees.

A key names a file in the same way on both machines, for example `orchestrator/ledger.md`. After each move, both machines
keep the hash of each file in last.jsonl. So the next move knows which side changed a file since then. For a file that is
not in there, the time of the change against the time in the file `owner` decides.
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

from threads import HOME, ORCHESTRATOR, local_env, owner

HERDR = HOME / ".herdr"
MOVE = HERDR / "move"  # The state of t3-move. Nothing of it goes to the other machine.
LAST = MOVE / "last.jsonl"
INCOMING = MOVE / "in"  # The bundles of the other machine.
BACKUPS = HERDR / "backups"
# Each machine has its own threads, tasks, and lists of stopped jobs. t3/install writes the skills.
OWN = re.compile(r"t3-thread|t3-[^/]*\.json|t3-[^/]*\.failures|owner|desktop-off.*|gaming-stopped-containers\.txt|desktop-timers-off\.txt"
                 r"|(starting|\.claude/skills|\.agents/skills)/.*|.*\.lock|(.*/)?\._[^/]*|[^/]*transcript[^/]*|claude-session|codex-session")
PRUNED = re.compile(r"node_modules|\.git|\.next|\.venv|__pycache__|profiles|archive-.*")
PICTURES = (".png", ".jpg", ".jpeg", ".mp4", ".mov", ".webm", ".wav")
SMALL, LARGE = 1024 * 1024, 20 * 1024 * 1024  # A file that changed since the last move can be as large as LARGE.
RECORD = re.compile(r"orchestrator/(ledger|digest|support-tracker)[^/]*\.md")  # These stay word for word.
TEXT = re.compile(r".*\.(md|sh|mjs|js|ts|py)|orchestrator/(bin/[^/]*|[^/]*\.json)")
NOTE = re.compile(rb"^\*\*(?:LAPTOP|DESKTOP|MOVE) NOTE.*?(?:\n[ \t]*\n|\Z)", re.M | re.S)  # It is only true on the old machine.


class Stop(Exception):
    """The move cannot go on. The text says what to do."""


def git(folder, *args, env=None, data=None):
    result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, input=data, env={**os.environ, **(env or {})})
    if result.returncode:
        raise Stop(f"git {args[0]} failed in {folder}: {result.stderr.decode(errors='replace').strip()[-400:]}")
    return result.stdout.decode(errors="surrogateescape").strip()


def git_ok(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True).returncode == 0


def git_root():
    return Path(local_env("HERDR_GIT_ROOT", str(HOME / "Git")))


def worktrees():
    """Each worktree of a worker, as (repo, name, folder)."""
    root = Path(local_env("HERDR_WORKTREES", str(HERDR / "worktrees")))
    return [(folder.parent.name, folder.name, folder) for folder in sorted(root.glob("*/*")) if (folder / ".git").exists()]


# Files

def encoded(path):
    """The name of the folder that Claude Code keeps for a project."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def path_of(key):
    area, _, rest = key.partition("/")
    if ".." in Path(rest).parts or not rest or rest.startswith("/"):
        raise Stop(f"this key is not valid: {key}")
    if area in ("orchestrator", "reports", "moved"):
        return HERDR / area / rest
    if area == "memory":
        kind, name, file = rest.split("/", 2)
        return HOME / ".claude-work/projects" / encoded((HERDR if kind == "herdr" else git_root()) / name) / "memory" / file
    raise Stop(f"this key is not valid: {key}")


def files_in(folder, depth):
    """Each file up to this depth. It follows no link."""
    try:
        entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            if depth > 1 and not PRUNED.fullmatch(entry.name):
                yield from files_in(entry.path, depth - 1)
        elif entry.is_file(follow_symlinks=False):
            yield Path(entry.path)


def since():
    """The time of the last move, in seconds. 0 when there was none."""
    _, when = owner()
    return datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp() if when else 0


def scan(me, moved_at):
    """Return ({key: path}, the files that stay here although they changed since the last move)."""
    found, left = {}, []

    def small(path):
        info = path.stat()
        if info.st_mtime > moved_at > 0:
            if info.st_size > LARGE:
                left.append(f"{path} ({info.st_size // SMALL} MB)")
            return info.st_size <= LARGE
        return info.st_size <= SMALL and path.suffix.lower() not in PICTURES

    for path in files_in(ORCHESTRATOR, 99):
        rest = str(path.relative_to(ORCHESTRATOR))
        if not OWN.fullmatch(rest):
            found[f"orchestrator/{rest}"] = path
    # A report can hold a copy of a whole repository, so only the top levels go along.
    for path in files_in(HERDR / "reports", 3):
        if small(path):
            found[f"reports/{path.relative_to(HERDR / 'reports')}"] = path
    # What the other machine sent here, when somebody changed it here.
    for path in files_in(HERDR / "moved", 99):
        if moved_at and path.stat().st_mtime > moved_at and small(path) and path.relative_to(HERDR / "moved").parts[0] != me:
            found[f"moved/{path.relative_to(HERDR / 'moved')}"] = path
    for kind, folders in (("herdr", [ORCHESTRATOR, HERDR / "reports"]), ("repo", sorted(git_root().glob("*")))):
        for folder in folders:
            for path in files_in(HOME / ".claude-work/projects" / encoded(folder) / "memory", 1):
                if path.suffix == ".md":
                    found[f"memory/{kind}/{folder.name}/{path.name}"] = path
    for repo, name, folder in worktrees():
        for path in files_in(folder / ".context", 3):
            if small(path):
                found[f"moved/{me}/{repo}/{name}/.context/{path.relative_to(folder / '.context')}"] = path
    return found, left


def sha(data):
    return hashlib.sha256(data).hexdigest()


def homes(text, old, new):
    """Change the paths of one home folder to those of the other one. A line that names both homes explains a move, and a
    line with `rhome=` belongs to a move script, so both stay."""
    old, new = str(old).encode(), str(new).encode()
    plain, other = (re.compile(re.escape(home) + rb"(?![\w-])") for home in (old, new))
    folder = re.compile(rb"(?<!\w)" + re.escape(encoded(old.decode()).encode()) + rb"(?=-)")
    if not plain.search(text) and not folder.search(text):
        return text
    return b"".join(line if b"rhome=" in line or (plain.search(line) and other.search(line))
                    else folder.sub(encoded(new.decode()).encode(), plain.sub(new, line)) for line in text.splitlines(keepends=True))


def is_text(key):
    return bool(TEXT.fullmatch(key)) and not RECORD.fullmatch(key)


def outgoing(key, path, there):
    """The content of this file for the other machine, whose home folder is `there`."""
    data = path.read_bytes()
    if is_text(key) and b"\0" not in data:
        if key.startswith("orchestrator/"):
            data = NOTE.sub(b"", data)
        data = homes(data, HOME, there)
    return data


def last():
    """{key: hash} after the last move. A later line wins."""
    return dict(json.loads(line) for line in LAST.read_text().splitlines()) if LAST.is_file() else {}


def remember(hashes):
    MOVE.mkdir(parents=True, exist_ok=True)
    new = LAST.with_suffix(".new")
    new.write_text("".join(json.dumps([key, value]) + "\n" for key, value in hashes.items()))
    new.replace(LAST)


def state_of(keys, moved_at):
    """{key: [hash, True when this machine changed the file since the last move]} of the files that exist here."""
    known, found = last(), {}
    for key in keys:
        path = path_of(key)
        if path.is_file():
            value = sha(path.read_bytes())
            found[key] = [value, value != known[key] if key in known else path.stat().st_mtime > moved_at]
    return found


def compare(here, there, gone):
    """Decide about each file. `here` is {key: (hash, hash for the other machine, changed here)}. `gone` are the files that
    this machine deleted since the last move. Return (to copy, to delete, kept there, changed on both sides)."""
    copy, kept, both = [], [], []
    for key, (_, wanted, changed) in here.items():
        hash_there, changed_there = there.get(key, (None, False))
        if hash_there == wanted:
            continue
        if hash_there is None:
            copy.append(key)
        elif changed and changed_there:
            both.append(key)
        elif changed:
            copy.append(key)
        elif changed_there:
            kept.append(key)
        # Else the two machines had their own version before the last move, so each one keeps it.
    return copy, [key for key in gone if key in there and not there[key][1]], kept, both


def pack(files, there, delete, stamp):
    """Write a tar with these files ({key: path}) and the orders for receive(). Return an open temporary file."""
    target = tempfile.TemporaryFile()
    with tarfile.open(fileobj=target, mode="w:gz", compresslevel=3) as tar:
        def add(name, data, info=None):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            if info:
                member.mtime, member.mode = info.st_mtime, info.st_mode & 0o777
            tar.addfile(member, io.BytesIO(data))
        add("orders.json", json.dumps({"delete": delete, "stamp": stamp}).encode())
        for key, path in files.items():
            add(f"files/{key}", outgoing(key, path, there), path.stat())
    target.seek(0)
    return target


def back_up(key, path, stamp):
    """Keep the version that this machine has now. A second run does not replace the first copy."""
    target = BACKUPS / f"move-{stamp}" / key
    if path.is_file() and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def receive(stream):
    """Write the files of pack(). Return how many."""
    count = 0
    BACKUPS.mkdir(parents=True, exist_ok=True)
    MOVE.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=stream, mode="r|gz") as tar, LAST.open("a") as journal:
        for member in tar:
            if member.name == "orders.json":  # It comes first.
                orders = json.loads(tar.extractfile(member).read())
                continue
            key = member.name.removeprefix("files/")
            path, data = path_of(key), tar.extractfile(member).read()
            back_up(key, path, orders["stamp"])
            path.parent.mkdir(parents=True, exist_ok=True)
            new = path.with_name(f".{path.name[:200]}.move")
            new.write_bytes(data)
            new.chmod(member.mode)
            os.utime(new, (member.mtime, member.mtime))
            new.replace(path)
            # After a stop in the middle, the next run must not take this file for a change of this machine.
            journal.write(json.dumps([key, sha(data)]) + "\n")
            journal.flush()
            count += 1
        for key in orders["delete"]:
            back_up(key, path_of(key), orders["stamp"])
            path_of(key).unlink(missing_ok=True)
    return count


def repair_paths(old, me, stamp):
    """Change the paths of the other home folder in every text file here, also in files that no run copied."""
    count, known = 0, last()
    for key, path in scan(me, since())[0].items():
        if key.startswith(f"moved/{me}/") or not is_text(key):
            continue
        before = path.read_bytes()
        after = before if b"\0" in before else homes(before, old, HOME)
        if after != before:
            info = path.stat()
            back_up(key, path, stamp)
            path.write_bytes(after)
            os.utime(path, (info.st_atime, info.st_mtime))
            if known.get(key) == sha(before):
                known[key] = sha(after)
            count += 1
    remember(known)
    return count


# Commits and edits

def repo_of(folder):
    """The clone of a worktree."""
    return Path(git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def snapshot(folder):
    """Return the commit that holds the files as they are now, with the new files. It is HEAD when nothing changed.
    The worktree and its index stay as they are."""
    head = git(folder, "rev-parse", "HEAD")
    large = [name for name in git(folder, "ls-files", "-o", "--exclude-standard", "-z").split("\0")
             if name and (folder / name).is_file() and (folder / name).stat().st_size > LARGE]
    index = Path(git(folder, "rev-parse", "--path-format=absolute", "--git-path", "index"))
    with tempfile.TemporaryDirectory() as temporary:
        env = {"GIT_INDEX_FILE": f"{temporary}/index"}
        if index.is_file():
            shutil.copy2(index, env["GIT_INDEX_FILE"])  # Git then reads only the files that changed.
        # Git refuses an exclude that names an ignored folder, and it skips an ignored folder anyway.
        ignored = not subprocess.run(["git", "-C", str(folder), "check-ignore", "-q", ".context"], capture_output=True).returncode
        git(folder, "add", "-A", "--", ".", *([] if ignored else [":(exclude,top).context"]), *[f":(exclude,top,literal){name}" for name in large], env=env)
        tree = git(folder, "write-tree", env=env)
    if tree == git(folder, "rev-parse", "HEAD^{tree}"):
        return head, head, large
    who = {f"GIT_{role}_{field}": value for role in ("AUTHOR", "COMMITTER") for field, value in (("NAME", "t3-move"), ("EMAIL", "t3-move@localhost"))}
    return head, git(folder, "commit-tree", tree, "-p", head, "-m", f"t3-move: the uncommitted edits of {folder.name}", env=who), large


def on_server(clone):
    """The commits that the other machine can fetch."""
    # As in herdr/lib/common.sh: in WSL, the helper of Git is a Windows program that waits for a click.
    login = ["-c", "credential.https://github.com.helper=", "-c", "credential.https://github.com.helper=!gh auth git-credential"]
    result = subprocess.run(["git", "-C", str(clone), *(login if shutil.which("gh") else []), "ls-remote", "--heads", "origin"], capture_output=True, text=True,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if result.returncode:
        raise Stop(f"origin of {clone} does not answer: {result.stderr.strip()[-300:]}")
    heads = [line.split()[0] for line in result.stdout.splitlines()]
    known = subprocess.run(["git", "-C", str(clone), "cat-file", "--batch-check=%(objectname)"], input="\n".join(heads),
                           capture_output=True, text=True).stdout.split("\n")
    return [line for line in known if line and not line.endswith("missing")]


def bundles(folder, moved_at):
    """Write one bundle for each repository with work that GitHub does not have. Return {repo: {clone, worktrees, branches}}.

    Each worktree goes along, and each local branch with a commit since the last move, also without a worktree.
    """
    found = {}
    for repo, name, tree in worktrees():
        clone = repo_of(tree)
        entry = found.setdefault(clone.name, {"clone": clone, "worktrees": {}, "branches": {}})
        head, edits, large = snapshot(tree)
        entry["worktrees"][name] = {"repo": repo, "branch": git(tree, "branch", "--show-current"), "head": head, "edits": edits, "large": large}
    folder.mkdir(parents=True, exist_ok=True)
    for name, entry in found.items():
        clone = entry.pop("clone")
        for line in git(clone, "for-each-ref", "refs/heads", "--format=%(committerdate:unix) %(objectname) %(refname:lstrip=2)").splitlines():
            when, commit, branch = line.split(" ", 2)
            if int(when) > moved_at > 0:
                entry["branches"][branch] = commit
        for tree in entry["worktrees"].values():
            if tree["branch"]:
                entry["branches"][tree["branch"]] = tree["head"]
        refs = {f"refs/move-out/wt/{key}": tree["edits"] for key, tree in entry["worktrees"].items()}
        refs.update({f"refs/move-out/heads/{branch}": commit for branch, commit in entry["branches"].items()})
        server = on_server(clone)
        unknown = [f"^{commit}" for commit in server]
        new = {ref: commit for ref, commit in refs.items() if git(clone, "rev-list", "-n", "1", "--stdin", data="\n".join([commit, *unknown]).encode())}
        entry["bundle"] = bool(new)
        if not new:
            continue
        orders = "".join(f"update {ref} {commit}\n" for ref, commit in new.items())
        git(clone, "update-ref", "--stdin", data=orders.encode())
        try:
            git(clone, "bundle", "create", str(folder / f"{name}.bundle"), "--stdin", data="\n".join([*new, *unknown]).encode())
        finally:
            git(clone, "update-ref", "--stdin", data="".join(f"delete {ref}\n" for ref in new).encode())
    (folder / "code.json").write_text(json.dumps(found, indent=1))
    return found


def take_bundles(source):
    """Put the commits of the other machine into the clones here. Return what a person must know.

    A branch that is new here starts at its commit. A branch that is behind and in no worktree moves forward. Every other
    branch stays, and its commits are in refs/move/<source>/.
    """
    folder, notes = INCOMING / source, []
    for name, entry in json.loads((folder / "code.json").read_text()).items():
        clone = git_root() / name
        if not (clone / ".git").exists():
            if entry["bundle"]:
                notes.append(f"There is no clone {clone} here. Its commits wait in {folder / (name + '.bundle')}.")
            continue
        fetch(clone)
        if entry["bundle"]:
            git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", str(folder / f"{name}.bundle"), f"+refs/move-out/*:refs/move/{source}/*")
        used = set(re.findall(r"^branch refs/heads/(.+)$", git(clone, "worktree", "list", "--porcelain"), re.M))
        for branch, commit in entry["branches"].items():
            if not git_ok(clone, "cat-file", "-e", f"{commit}^{{commit}}"):
                notes.append(f"{name}: the commit {commit[:9]} of {branch} is not here.")
            elif not git_ok(clone, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"):
                git(clone, "branch", "--no-track", branch, commit)
            elif git_ok(clone, "merge-base", "--is-ancestor", commit, f"refs/heads/{branch}") or branch in used:
                pass  # apply() moves a worktree.
            elif git_ok(clone, "merge-base", "--is-ancestor", f"refs/heads/{branch}", commit):
                git(clone, "update-ref", f"refs/heads/{branch}", commit)
            else:
                notes.append(f"{name}: {branch} has other commits here. The ones of {source} are in {commit[:9]}.")
    return notes


def fetch(clone):
    """The login of Git differs between the machines. herdr/lib/common.sh knows both."""
    command = shutil.which("herdr-wt-new")
    if not command:
        raise Stop("herdr-wt-new is missing. Run herdr/install first.")
    common = Path(command).resolve().parents[1] / "lib/common.sh"
    result = subprocess.run(["bash", "-c", '. "$1"; fetch_origin "$2"', "_", common, clone], capture_output=True, text=True)
    if result.returncode:
        raise Stop(f"git fetch failed in {clone}: {result.stderr.strip()[-300:]}")


def apply(folder):
    """Bring the commits, the edits, and the notes of the other machine into this worktree. Return what it did, or None
    when nothing waits. It refuses before it changes anything."""
    folder = Path(git(folder, "rev-parse", "--show-toplevel"))
    clone, branch = repo_of(folder), git(folder, "branch", "--show-current")
    found = []
    for file in INCOMING.glob("*/code.json"):
        for name, tree in json.loads(file.read_text()).get(clone.name, {}).get("worktrees", {}).items():
            if (name == folder.name and tree["branch"] == branch) or (branch and tree["branch"] == branch):
                found.append((file.stat().st_mtime, file.parent.name, name, tree))
    if not found:
        return None
    _, source, name, tree = max(found, key=lambda item: item[0])
    done = MOVE / "applied" / tree["edits"]
    notes = HERDR / "moved" / source / tree["repo"] / name / ".context"
    if done.exists():
        return None
    head, edits = tree["head"], tree["edits"]
    kept = f"They are in the commit {edits[:9]} of {clone}."
    if not git_ok(folder, "cat-file", "-e", f"{edits}^{{commit}}"):
        raise Stop(f"the work of {name} from {source} is not in {clone}. Run t3-move again on {source}.")
    ahead = git_ok(folder, "merge-base", "--is-ancestor", head, "HEAD")
    if not ahead and not git_ok(folder, "merge-base", "--is-ancestor", "HEAD", head):
        raise Stop(f"{folder} has other commits than {source}, so nothing changed. Merge them by hand. {kept}")
    if (edits != head or not ahead) and git(folder, "status", "--porcelain", "--", ".", ":(exclude,top).context"):
        raise Stop(f"{folder} has its own edits, so nothing changed. Commit them, then run t3-move --apply again. {kept}")
    did = []
    if not ahead:
        git(folder, "merge", "--ff-only", "--quiet", head)
        did.append(f"its commits up to {head[:9]}")
    if edits != head:
        patch = subprocess.run(["git", "-C", str(folder), "diff", "--binary", "--no-ext-diff", head, edits], capture_output=True, check=True).stdout
        if subprocess.run(["git", "-C", str(folder), "apply", "--whitespace=nowarn", "-"], input=patch, capture_output=True).returncode:
            raise Stop(f"the edits of {source} do not fit on {folder}. {kept}")
        did.append("its uncommitted edits")
    count = 0
    for path in files_in(notes, 99):
        target = folder / ".context" / path.relative_to(notes)
        if target.is_file() and (target.stat().st_mtime >= path.stat().st_mtime or target.read_bytes() == path.read_bytes()):
            continue
        if target.is_file():
            back_up(f"moved/{source}/{tree['repo']}/{name}/.context-before/{path.relative_to(notes)}", target, f"apply-{time.strftime('%Y%m%dT%H%M%S')}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        count += 1
    if count:
        did.append(f"{count} files of .context")
    done.parent.mkdir(parents=True, exist_ok=True)
    done.write_text(f"{folder}\n")
    return f"{folder}: took {', '.join(did) or 'nothing new'} from {source}."
