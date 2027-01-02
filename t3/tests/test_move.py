"""t3-move: both directions between two temporary home folders. Git and all our scripts are real. T3 Code, systemd, launchd,
Docker, Windows, and the connection between the machines are stand-ins."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scratch import T3

HERDR = T3.parent / "herdr"
MOVED_AT = datetime.now(timezone.utc) - timedelta(hours=5)
TIMERS = "| name | when | repeat | to | prompt |\n|---|---|---|---|---|\n"

T3_STUB = """#!/usr/bin/env python3
import json, os, pathlib, sys
home, args = pathlib.Path(os.environ["HOME"]), sys.argv[1:]
with (home / "t3-calls").open("a") as calls:
    calls.write(json.dumps(args) + "\\n")
threads = json.loads((home / "threads.json").read_text())
if args[:2] == ["thread", "list"]:
    print(json.dumps([thread for thread in threads if thread["projectId"] == args[args.index("--project") + 1]]))
elif args[:2] == ["thread", "show"]:
    print(json.dumps({"thread": next(thread for thread in threads if thread["threadId"] == args[2])}))
"""
# The server of T3 Code. A worker that gets the message of t3-move writes its handoff, unless the file `deaf` exists.
NODE_STUB = """#!/usr/bin/env python3
import json, os, pathlib, re, sys
home = pathlib.Path(os.environ["HOME"])
path, answers = home / "tasks.json", []
tasks = json.loads(path.read_text()) if path.exists() else []
for tag, data in json.load(sys.stdin):
    with (home / "rpc").open("a") as log:
        log.write(json.dumps([tag, data]) + "\\n")
    value = None
    if tag == "scheduledTasks.subscribe":
        value = {"tasks": tasks}
    elif tag == "scheduledTasks.upsert":
        tasks = [task for task in tasks if task["id"] != data["id"]] + [{"lastRunAt": None, "createdAt": "2026-01-01T00:00:00Z", **data}]
    elif tag == "scheduledTasks.delete":
        tasks = [task for task in tasks if task["id"] != data["id"]]
    elif tag == "orchestration.dispatchCommand" and not (home / "deaf").exists():
        if found := re.search(r"bring (\\S+handoff.md) up to date", data["text"]):
            file = pathlib.Path(found[1])
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("next: the test\\n")
    answers.append({"_tag": "Success", "value": value})
path.write_text(json.dumps(tasks))
print(json.dumps(answers))
"""
LOG_STUB = '#!/bin/bash\necho "$(basename "$0") $*" >>"$HOME/log"\n'
SYSTEMCTL = LOG_STUB + """case "$*" in
  *is-active*) echo inactive; exit 3 ;;
  *list-unit-files*) cat "$HOME/enabled" 2>/dev/null ;;
  *" disable "*) for unit in "$@"; do [ ! -L "$HOME/.config/systemd/user/$unit" ] || rm "$HOME/.config/systemd/user/$unit"; done ;;
  *"cat old-look.timer") printf '[Timer]\\nOnCalendar=2026-12-30 08:00\\nPersistent=true\\n' ;;
esac
exit 0
"""


class Machine:
    def __init__(self, folder, role, peer):
        self.home, self.role = folder / role, role
        self.bin = self.home / ".local/bin"
        self.work = self.home / ".herdr/orchestrator"
        self.git_root = self.home / ("Git" if role == "laptop" else "dev")
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}:{Path(sys.executable).parent}:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin",
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "T3_MOVE_PAUSE": "0.05", "T3_MOVE_SAVE_SECONDS": "1",
                    **{f"GIT_{who}_{what}": "a@b.c" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
        for name, text in (("t3", T3_STUB), ("node", NODE_STUB), ("systemctl", SYSTEMCTL), ("hc", LOG_STUB), ("launchctl", LOG_STUB), ("open", LOG_STUB),
                           ("docker", LOG_STUB + '[ "$1" != ps ] || printf "db\\napi\\n"\n'), ("gh", "#!/bin/sh\nexit 1\n"),
                           ("ssh", LOG_STUB + 'printf "\\nfree GB 41\\n"\n')):
            self.write(self.bin / name, text, 0o755)
        # The connection: the last argument is the line for the shell of the other machine.
        self.shell = folder / f"to-{peer}"
        self.write(self.home / ".config/herdr-core/local.env", f"HERDR_ROLE={role}\nHERDR_PEER={peer}\nHERDR_GIT_ROOT=$HOME/{self.git_root.name}\n"
                   f'HERDR_MOVE_SHELL="{self.shell}"\nHERDR_WINDOWS_SSH="a b@desktop"\n')
        state = self.home / ".t3/userdata/statev2.sqlite"
        state.parent.mkdir(parents=True)
        with sqlite3.connect(state) as db:
            db.execute("create table projection_projects (project_id, workspace_root, deleted_at)")
            db.executemany("insert into projection_projects values (?, ?, null)", [
                ("p-work", str(self.work)), ("p-reports", str(self.home / ".herdr/reports")), ("p-shop", str(self.git_root / "shop"))])
            db.execute("create table orchestration_v2_projection_runs (run_id, thread_id, requested_at, completed_at, payload_json)")
            db.execute("create table scheduled_tasks (task_id, prompt)")
            db.executemany("insert into scheduled_tasks values (?, 'x')", [("herdr-timer:old:0900",), ("his-own",)])
        db.close()
        self.write(self.work / "t3-thread", f"{role}-orchestrator\n")
        self.write(self.work / "owner", f"laptop {MOVED_AT:%Y-%m-%dT%H:%M:%SZ}\n")
        (self.home / ".herdr/reports").mkdir()
        self.threads()

    def write(self, path, text, mode=0o644, hours=0):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)
        if hours:
            os.utime(path, (time.time() - hours * 3600,) * 2)
        return path

    def threads(self, *more):
        def thread(key, title, project, **fields):
            return {"threadId": key, "title": title, "projectId": project, "status": "completed", "settled": False, "createdBy": "agent", "waitingForInput": False,
                    "latestRunId": "r", "worktreePath": None, "providerInstanceId": "claudeAgent", "model": "claude-opus-5-6", **fields}
        self.write(self.home / "threads.json", json.dumps([
            thread(f"{self.role}-orchestrator", "orchestrator", "p-work"), thread(f"{self.role}-routines", "routines", "p-reports"),
            *[thread(**item) for item in more]]))

    def run(self, *command, exit_code=0):
        result = subprocess.run([str(part) for part in command], env=self.env, cwd=self.home, stdin=subprocess.DEVNULL, text=True,
                                capture_output=True, timeout=80)
        assert result.returncode == exit_code, result.stdout + result.stderr
        return result.stdout + result.stderr

    def git(self, *args):
        return self.run("git", *args).strip()

    def lines(self, name):
        path = self.home / name
        return path.read_text().splitlines() if path.exists() else []

    def sent(self, to):
        return [call[-1] for call in map(json.loads, self.lines("t3-calls")) if call[:2] == ["thread", "send"] and call[2] == to]


class Move(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="t3-move-", ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        folder = Path(directory.name).resolve()
        self.laptop, self.desktop = Machine(folder, "laptop", "desktop"), Machine(folder, "desktop", "laptop")
        for here, there in ((self.laptop, self.desktop), (self.desktop, self.laptop)):
            names = " ".join(f"{key}='{value}'" for key, value in there.env.items())
            # The file `cut` holds a word. The first line with this word fails, as at a lost connection.
            here.write(here.shell, f'#!/bin/bash\ncut={folder}/cut\nif [ -f "$cut" ] && [[ "$1" == *"$(cat "$cut")"* ]]; then rm "$cut"; '
                       f'echo lost >&2; exit 255; fi\ncd {there.home}; exec env -i {names} sh -c "$1"\n', 0o755)
        self.cut = folder / "cut"
        for name in ("agent-skills", "shop"):
            seed, bare = folder / f"seed-{name}", folder / f"{name}.git"
            seed.mkdir()
            if name == "agent-skills":
                for part in (T3, HERDR):
                    shutil.copytree(part, seed / part.name, ignore=shutil.ignore_patterns("tests", "__pycache__"))
            (seed / "a.txt").write_text("one\n")
            git = self.laptop.git
            git("init", "-q", "-b", "master", seed)
            git("-C", seed, "add", "-A")
            git("-C", seed, "commit", "-qm", "first")
            git("clone", "-q", "--bare", seed, bare)
            for machine in (self.laptop, self.desktop):
                git("clone", "-q", bare, machine.git_root / name)
        for machine in (self.laptop, self.desktop):
            for script in ("herdr-worker", "herdr-wt-new", "herdr-claude-usage"):
                (machine.bin / script).symlink_to(machine.git_root / "agent-skills/herdr/bin" / script)
        self.laptop.run(self.laptop.git_root / "agent-skills/t3/install", "laptop")
        for machine in (self.laptop, self.desktop):  # What the last move left: the same files on both sides.
            for name in ("ledger.md", "digest.md", "support-tracker.md"):
                machine.write(machine.work / name, f"{name}\n", hours=9)
            machine.write(machine.work / "timers.md", TIMERS, hours=9)
        # Jobs.
        self.laptop.write(self.laptop.home / "Library/LaunchAgents/local.herdr.reader.plist", "<plist/>")
        self.laptop.write(self.laptop.home / "Library/LaunchAgents/com.other.plist", "<plist/>")
        self.desktop.write(self.desktop.work / "desktop-timers-off.txt", "reader.timer\nold-look.timer\n")
        self.desktop.write(self.desktop.work / "gaming-stopped-containers.txt", "db\n")
        self.desktop.write(self.desktop.home / ".config/herdr-core/busy", "")

    def handoff(self, machine):
        machine.write(machine.work / "move-handoff.md", "start here\n")

    def move(self, source, to, *more, exit_code=0):
        return source.run("t3-move", "--to", to, *more, exit_code=exit_code)

    def worktree(self, machine, name="ptrandev-cart"):
        return machine.home / ".herdr/worktrees/shop" / name

    def work_on(self, machine):
        """A worker with a branch: one local merge, one edit, one new file, and notes."""
        machine.run("herdr-wt-new", "shop", "ptrandev/cart")
        tree = self.worktree(machine)
        machine.git("-C", tree, "checkout", "-qb", "side")
        machine.write(tree / "side.txt", "side\n")
        machine.git("-C", tree, "add", "side.txt")
        machine.git("-C", tree, "commit", "-qm", "side")
        machine.git("-C", tree, "checkout", "-q", "ptrandev/cart")
        machine.git("-C", tree, "merge", "-q", "--no-ff", "-m", "merge", "side")
        machine.write(tree / "a.txt", "one\ntwo\n")
        machine.write(tree / "new.bin", "new\n")
        machine.threads({"key": "w-cart", "title": "cart", "project": "p-shop", "worktreePath": str(tree)})
        return tree

    def test_there_and_back(self):
        laptop, desktop = self.laptop, self.desktop
        self.handoff(laptop)
        tree = self.work_on(laptop)
        head = laptop.git("-C", tree, "rev-parse", "HEAD")
        both = f"Read {desktop.home} as {laptop.home}.\n"
        laptop.write(laptop.work / "ledger.md", f"ledger.md\n- x STARTED cart (ultra, claude-opus-5-6 high, ship) on laptop, {laptop.home}/x\n")
        laptop.write(laptop.work / "briefs/cart.md", f"**LAPTOP NOTE. Read this first.**\nThe desktop is OFF.\n\nSee {laptop.home}/Git/shop and {laptop.home}-old.\n{both}"
                     f"cd ~/.claude-work/projects/{str(laptop.home).replace('/', '-').replace('.', '-').replace('_', '-')}--herdr-x\n  rhome={laptop.home}\n")
        laptop.write(laptop.home / ".herdr/reports/cart/notes.md", f"{laptop.home}/a\n")
        laptop.write(laptop.home / ".herdr/reports/cart/new.png", "picture of today")
        laptop.write(laptop.home / ".herdr/reports/cart/old.png", "old picture", hours=48)
        memory = f".claude-work/projects/{laptop.run('sh', '-c', 'echo $HOME/.herdr/orchestrator | sed s/[^A-Za-z0-9]/-/g').strip()}/memory/fact.md"
        laptop.write(laptop.home / memory, "a fact\n")
        # A stopped run of the old script left this path, and no run copies the file.
        desktop.write(desktop.home / ".herdr/reports/left/notes.md", f"{laptop.home}/left\n", hours=9)
        for machine, text in ((laptop, "mine"), (desktop, "its own")):  # They differed before the last move.
            machine.write(machine.home / ".herdr/reports/own.md", text, hours=48)
        due = datetime.now() - timedelta(minutes=2)

        output = self.move(laptop, "desktop")
        self.assertIn("proved: ledger.md, digest.md, support-tracker.md are equal", output)
        for name in ("ledger.md", "digest.md", "support-tracker.md"):
            self.assertEqual((desktop.work / name).read_bytes(), (laptop.work / name).read_bytes())
        brief = (desktop.work / "briefs/cart.md").read_text()
        self.assertNotIn("LAPTOP NOTE", brief)
        self.assertNotIn("is OFF", brief)
        self.assertIn(f"See {desktop.home}/Git/shop and {laptop.home}-old.\n{both}", brief)
        self.assertIn("-desktop--herdr-x\n", brief)
        self.assertIn(f"rhome={laptop.home}\n", brief)
        self.assertTrue((desktop.home / "Git/shop/a.txt").is_file())  # The laptop calls this folder Git.
        reports = desktop.home / ".herdr/reports"
        self.assertEqual((reports / "cart/notes.md").read_text(), f"{desktop.home}/a\n")
        self.assertEqual((reports / "left/notes.md").read_text(), f"{desktop.home}/left\n")
        self.assertEqual((reports / "own.md").read_text(), "its own")
        self.assertEqual([path.name for path in sorted((reports / "cart").iterdir())], ["new.png", "notes.md"])
        self.assertEqual((desktop.home / memory.replace("-laptop-", "-desktop-")).read_text(), "a fact\n")
        # The records that the desktop had are in the backup.
        self.assertEqual([path.read_text() for path in (desktop.home / ".herdr/backups").glob("move-*/orchestrator/ledger.md")], ["ledger.md\n"])
        # One machine has the work.
        self.assertEqual((desktop.work / "owner").read_text(), (laptop.work / "owner").read_text())
        self.assertTrue((laptop.work / "owner").read_text().startswith("desktop "))
        desktop.run("t3-move", "--owner")
        laptop.run("t3-move", "--owner", exit_code=1)
        for command in (["t3-timers"], ["t3-takeover", "--auto"], ["t3-orchestrator", "--watch"], ["t3-orchestrator"], ["t3-note", "--send"], ["t3-openai-watch"],
                        ["t3-worker", "--name", "x", "--model", "opus", "--effort", "low", "--parent", "p"]):
            self.assertIn("the work is on the desktop since", laptop.run(*command, exit_code=1), command)
        laptop.run("t3-inbox", "--pass-on", exit_code=1)
        laptop.run("t3-note", "cart", "a result")  # It goes to the machine with the work.
        self.assertIn("hc exec --on desktop", "\n".join(laptop.lines("log")))
        # T3 Code of the desktop stopped before anything else, and its old tasks are gone. His own task stays.
        log = desktop.lines("log")
        self.assertEqual(log[0], "systemctl --user stop t3-orchestrator.timer t3-orchestrator.service t3code.service")
        self.assertLess(log.index("systemctl --user is-active t3code.service"), log.index("systemctl --user start herdr-core.service t3code.service"))
        with sqlite3.connect(desktop.home / ".t3/userdata/statev2.sqlite") as db:
            self.assertEqual(db.execute("select task_id from scheduled_tasks").fetchall(), [("his-own",)])
        db.close()
        self.assertTrue(list((desktop.home / ".herdr/backups").glob("scheduled-tasks-*.json")))
        for line in ("docker start db", "systemctl --user enable --now t3-orchestrator.timer", "systemctl --user enable --now reader.timer"):
            self.assertIn(line, log)
        self.assertNotIn("systemctl --user enable --now old-look.timer", log)
        self.assertFalse((desktop.home / ".config/herdr-core/busy").exists())
        self.assertIn("launchctl bootout", "\n".join(laptop.lines("log")))
        self.assertEqual([path.name for path in (laptop.home / "Library/LaunchAgents").iterdir()], ["com.other.plist"])
        # The orchestrator there got one message, with the list of the workers.
        (text,) = desktop.sent("desktop-orchestrator")
        self.assertTrue(text.startswith("Automatic message from t3-move,"))
        workers = (desktop.work / "move-workers.md").read_text()
        self.assertIn("t3-worker --on local --name cart --repo shop --branch ptrandev/cart --model claude-opus-5-6 --effort high --ship", workers)
        self.assertNotIn("MISSING", workers)
        # The worker starts there: the branch has the merge, and the edits are uncommitted.
        desktop.run("herdr-wt-new", "shop", "ptrandev/cart")
        there = self.worktree(desktop)
        self.assertIn("its uncommitted edits", desktop.run("t3-move", "--apply", there))
        self.assertEqual(desktop.git("-C", there, "rev-parse", "HEAD"), head)
        self.assertEqual(desktop.git("-C", there, "status", "--porcelain", "--", ".", ":(exclude).context"), "M a.txt\n?? new.bin")
        self.assertEqual((there / ".context/handoff.md").read_text(), "next: the test\n")
        self.assertIn("nothing waits", desktop.run("t3-move", "--apply", there))
        # The source keeps its edits as they were.
        self.assertEqual(laptop.git("-C", tree, "status", "--porcelain", "--", ".", ":(exclude).context"), "M a.txt\n?? new.bin")

        # And back, after some work.
        desktop.git("-C", there, "commit", "-qam", "two")
        new_head = desktop.git("-C", there, "rev-parse", "HEAD")
        desktop.write(there / "a.txt", "one\ntwo\nthree\n")
        desktop.threads({"key": "d-cart", "title": "cart", "project": "p-shop", "worktreePath": str(there)})
        desktop.write(desktop.work / "ledger.md", (desktop.work / "ledger.md").read_text() + "- news of the desktop\n")
        desktop.write(desktop.work / "timers.md", f"{TIMERS}| check | {due.minute} {due.hour} * * * | yes | routines | look |\n")
        (desktop.work / "briefs/cart.md").rename(desktop.work / "briefs/cart-2.md")
        desktop.write(desktop.home / "enabled", "t3-orchestrator.timer enabled\nherdr-backup.timer enabled\nlogrotate.timer enabled\n")
        linked, target = desktop.home / ".config/systemd/user/herdr-backup.timer", desktop.git_root / "agent-skills/herdr/systemd/herdr-backup.timer"
        linked.symlink_to(target)
        laptop.git("-C", tree, "checkout", "-q", "--", "a.txt")
        (tree / "new.bin").unlink()
        self.handoff(desktop)
        os.utime(desktop.work / "move-handoff.md", (time.time() + 2,) * 2)  # The test is faster than the clock of `owner`.
        (desktop.home / ".config/systemd/user/reader.timer").write_text("")
        self.move(desktop, "laptop")
        self.assertIn("news of the desktop", (laptop.work / "ledger.md").read_text())
        self.assertFalse((laptop.work / "briefs/cart.md").exists())
        self.assertIn(f"See {laptop.home}/Git/shop", (laptop.work / "briefs/cart-2.md").read_text())
        self.assertTrue(list((laptop.home / ".herdr/backups").glob("move-*/orchestrator/briefs/cart.md")))
        self.assertEqual((laptop.git("-C", tree, "rev-parse", "HEAD"), (tree / "a.txt").read_text()), (new_head, "one\ntwo\nthree\n"))
        self.assertIn("Its thread here is w-cart", (laptop.work / "move-workers.md").read_text())
        laptop.run("t3-move", "--owner")
        desktop.run("t3-timers", exit_code=1)
        self.assertEqual(sorted(path.name for path in (laptop.home / "Library/LaunchAgents").iterdir()),
                         ["com.other.plist", "local.herdr.reader.plist", "local.herdr.t3-backup.plist", "local.herdr.t3-orchestrator.plist"])
        log = desktop.lines("log")
        self.assertIn("systemctl --user disable --now t3-orchestrator.timer herdr-backup.timer", log)
        self.assertEqual(linked.readlink(), target)  # `disable` deletes this link, so the move puts it back.
        self.assertIn("docker stop db api", log)
        self.assertEqual((desktop.work / "gaming-stopped-containers.txt").read_text(), "db\napi\n")
        self.assertTrue((desktop.home / ".config/herdr-core/busy").exists())
        for _ in range(60):
            if any("WSL and Docker are off, free GB 41" in text for text in laptop.sent("laptop-orchestrator")):
                break
            time.sleep(0.2)
        else:
            self.fail((laptop.home / ".herdr/move/wsl-off.log").read_text())

    def test_both_sides_changed(self):
        laptop, desktop = self.laptop, self.desktop
        self.handoff(laptop)
        laptop.write(laptop.work / "ledger.md", "laptop\n")
        desktop.write(desktop.work / "ledger.md", "desktop\n")
        desktop.write(desktop.work / "briefs/late.md", "only here\n")
        laptop.write(laptop.work / "briefs/new.md", "new\n")
        output = self.move(laptop, "desktop", exit_code=1)
        self.assertIn(f"changed on both machines since the last move, so nothing was copied:\n  {laptop.work}/ledger.md", output)
        self.assertEqual((desktop.work / "ledger.md").read_text(), "desktop\n")
        self.assertFalse((desktop.work / "briefs/new.md").exists())
        self.assertEqual((laptop.home / ".herdr/move/conflicts/orchestrator/ledger.md").read_text(), "desktop\n")
        self.assertTrue((desktop.work / "owner").read_text().startswith("laptop"))
        self.assertIn("The work is still here", laptop.sent("laptop-orchestrator")[-1])
        laptop.write(laptop.work / "ledger.md", "laptop\ndesktop\n")
        self.move(laptop, "desktop", "--merged")
        self.assertEqual((desktop.work / "ledger.md").read_text(), "laptop\ndesktop\n")
        self.assertEqual((desktop.work / "briefs/late.md").read_text(), "only here\n")
        self.assertEqual([path.read_text() for path in (desktop.home / ".herdr/backups").glob("move-*/orchestrator/ledger.md")], ["desktop\n"])

    def test_a_stopped_run_goes_on(self):
        laptop, desktop = self.laptop, self.desktop
        self.handoff(laptop)
        laptop.write(laptop.work / "ledger.md", "first\n")
        for number, step in enumerate(("there receive", "there code", "there finish", "there own", "there start")):
            self.cut.write_text(step)
            self.assertIn("lost", self.move(laptop, "desktop", exit_code=1), step)
            self.assertFalse(self.cut.exists())
            if number < 3:  # The work goes on here between two runs, and that is no change of both sides.
                laptop.run("t3-move", "--owner")
                laptop.write(laptop.work / "ledger.md", f"after {step}\n")
        self.assertIn("has the work already", laptop.sent("laptop-orchestrator")[-1])
        self.move(laptop, "desktop")
        self.assertEqual((desktop.work / "ledger.md").read_text(), "after there finish\n")
        self.assertEqual(len(desktop.sent("desktop-orchestrator")), 1)
        desktop.run("t3-move", "--owner")
        self.assertIn("the work is on the desktop already", self.move(laptop, "desktop", exit_code=1))

    def test_a_worker_that_does_not_save(self):
        laptop = self.laptop
        laptop.threads({"key": "w-1", "title": "deaf-one", "project": "p-reports"})
        self.assertIn("move-handoff.md first", self.move(laptop, "desktop", exit_code=1))
        self.handoff(laptop)
        laptop.write(laptop.home / "deaf", "")
        self.assertIn("did not save in", self.move(laptop, "desktop", exit_code=1))
        self.assertIn("the timers run here again", laptop.run("t3-move", "--cancel"))
        self.assertIn("local.herdr.reader.plist", [path.name for path in (laptop.home / "Library/LaunchAgents").iterdir()])
        laptop.run("t3-move", "--cancel", exit_code=1)
        self.move(laptop, "desktop", "--without", "deaf-one")
        self.assertIn("MISSING", (self.desktop.work / "move-workers.md").read_text())

    def test_a_worker_with_a_question(self):
        self.handoff(self.laptop)
        self.laptop.threads({"key": "w-1", "title": "asks", "project": "p-reports", "waitingForInput": True})
        self.assertIn("asks waits for an answer", self.move(self.laptop, "desktop", exit_code=1))
        self.assertNotIn("dispatchCommand", "".join(self.laptop.lines("rpc")))

    def test_check_changes_nothing(self):
        laptop, desktop = self.laptop, self.desktop
        desktop.run(desktop.git_root / "agent-skills/t3/install", "desktop")
        self.handoff(laptop)
        laptop.write(laptop.work / "ledger.md", "new\n")

        def files(machine):
            return {str(path): path.read_bytes() for path in machine.home.rglob("*") if path.is_file() and "__pycache__" not in str(path)
                    and path.name != ".motd_shown"}  # The login shell of Ubuntu writes this one.
        before = files(laptop), files(desktop)
        self.assertIn("  copy: orchestrator/ledger.md", self.move(laptop, "desktop", "--check"))
        self.assertEqual((files(laptop), files(desktop)), before)

    def test_apply_refuses_other_work(self):
        laptop, desktop = self.laptop, self.desktop
        self.handoff(laptop)
        self.work_on(laptop)
        desktop.run("herdr-wt-new", "shop", "ptrandev/cart")
        there = self.worktree(desktop)
        desktop.write(there / "a.txt", "work of the desktop\n")
        self.move(laptop, "desktop")
        self.assertIn("**Do this by hand.**", (desktop.work / "move-workers.md").read_text())
        self.assertEqual((there / "a.txt").read_text(), "work of the desktop\n")
        desktop.git("-C", there, "commit", "-qam", "other")
        self.assertIn("has other commits than laptop", desktop.run("t3-move", "--apply", there, exit_code=1))


if __name__ == "__main__":
    unittest.main()
