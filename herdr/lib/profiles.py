#!/usr/bin/env python3
"""The Claude Code logins of this setup, one folder for each. This file owns their names and folders.

  profiles.py names            print each profile and its folder
  profiles.py dir PROFILE      print the folder name of one profile, below the home folder
  profiles.py prepare          make every folder ready: links, settings, trust, onboarding, and memory
  profiles.py memory DIR CWD   give the profile folder DIR the work memory for a session in CWD

It never reads, copies, or writes a login. Phillip signs in to each folder himself. A second run changes
nothing. It keeps every setting that a folder already has.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parents[2]
PROFILES = {"ultra": ".claude-work", "team": ".claude-team", "personal": ".claude-personal"}
ALIASES = {"work": "ultra"}  # The name before there were two work logins.
WORK = ("ultra", "team")
# ~/.claude is the folder of a plain `claude`. No profile uses it, but it holds the skills and old sessions.
FOLDERS = (".claude", *PROFILES.values())
MAIN = HOME / PROFILES["ultra"]
# Settings of the work folder that can name work services. The personal folder does not get them.
WORK_SETTINGS = ("env", "hooks", "enabledPlugins", "extraKnownMarketplaces", "enabledMcpjsonServers",
                 "enableAllProjectMcpServers", "apiKeyHelper", "forceLoginMethod", "forceLoginOrgUUID")
# Answers to the questions of a first start. They hold no account data.
ONBOARDING = ("hasCompletedOnboarding", "lastOnboardingVersion", "hasSeenTasksHint", "hasSeenAutoDefaultNotice",
              "hasSeenAutoModeOutsideReadPrompt", "hasSeenAutoModeEntryWarning", "hasSeenAutoDefaultNudge",
              "hasCompletedClaudeInChromeOnboarding", "lastReleaseNotesSeen", "autoUpdates", "installMethod",
              "autoUpdatesProtectedForNative")


def name_of(profile):
    """Return the current name of a profile, or None when there is no such profile."""
    profile = ALIASES.get(profile, profile)
    return profile if profile in PROFILES else None


def slug(folder):
    return re.sub(r"[^a-zA-Z0-9-]", "-", str(folder))


def read(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def write(path, data):
    new = path.with_name(f"{path.name}.herdr-new")
    new.touch(mode=0o600)
    new.write_text(json.dumps(data, indent=2) + "\n")
    if path.exists():
        new.chmod(path.stat().st_mode & 0o777)
    new.replace(path)
    print(f"wrote {path}")


def link(source, target):
    if target.is_symlink() and os.readlink(target) == str(source):
        return
    if target.exists() and not target.is_symlink():
        print(f"skip {target}: a real file is in the way", file=sys.stderr)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    target.symlink_to(source)
    print(f"linked {target}")


def link_memory(folder, project):
    """Let the profile folder read and write the work memory of one project."""
    source, target = MAIN / "projects" / project / "memory", folder / "projects" / project / "memory"
    source.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.samefile(source):
        return
    if target.is_dir() and not target.is_symlink() and not any(target.iterdir()):
        target.rmdir()  # Claude Code makes an empty folder when a session starts without the link.
    link(source, target)


def project_of(cwd):
    """Claude Code keeps one memory for all worktrees of a repository, under its main checkout."""
    git = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True)
    common = Path(git.stdout.strip()) if git.returncode == 0 else None
    return slug(common.parent if common and common.name == ".git" else Path(cwd).resolve())


def prepare(profile):
    folder = HOME / PROFILES[profile]
    folder.mkdir(mode=0o700, exist_ok=True)
    for source in sorted((REPO / "global").glob("*.md")):
        link(source, folder / source.name)
    if not (folder / "skills").is_dir():
        link(HOME / ".claude/skills", folder / "skills")
    if profile == "ultra":
        return

    if not (folder / "settings.json").exists():
        settings = read(MAIN / "settings.json")
        if profile not in WORK:
            settings = {key: value for key, value in settings.items() if key not in WORK_SETTINGS}
            if mode := settings.pop("permissions", {}).get("defaultMode"):
                settings["permissions"] = {"defaultMode": mode}
        if settings:
            write(folder / "settings.json", settings)

    if profile in WORK:
        extras = ["agents", "commands", "keybindings.json"]
        if read(folder / "settings.json").get("enabledPlugins"):
            extras.append("plugins")
        for name in extras:
            if (MAIN / name).exists():
                link(MAIN / name, folder / name)

    source, state = read(MAIN / ".claude.json"), read(folder / ".claude.json")
    before = json.dumps(state)
    for key in ONBOARDING:
        if key in source:
            state.setdefault(key, source[key])
    if profile in WORK and source.get("mcpServers"):
        state.setdefault("mcpServers", source["mcpServers"])
    # A trusted folder covers the folders below it. Herdr makes each worktree and report folder itself.
    trusted = [str(HOME / ".herdr")]
    if profile in WORK:
        trusted += [path for path, project in source.get("projects", {}).items()
                    if project.get("hasTrustDialogAccepted") and Path(path).is_dir()]
    for path in trusted:
        state.setdefault("projects", {}).setdefault(path, {}).setdefault("hasTrustDialogAccepted", True)
    if json.dumps(state) != before:
        write(folder / ".claude.json", state)

    if profile in WORK:
        for memory in sorted((MAIN / "projects").glob("*/memory")):
            if any(memory.iterdir()):
                link_memory(folder, memory.parent.name)


def main(args):
    if args == ["names"]:
        for name, folder in PROFILES.items():
            print(name, folder)
    elif len(args) == 2 and args[0] == "dir":
        name = name_of(args[1])
        if not name:
            print(f"no profile '{args[1]}': use {', '.join(PROFILES)}", file=sys.stderr)
            return 1
        print(PROFILES[name])
    elif args == ["prepare"]:
        for name in PROFILES:
            prepare(name)
    elif len(args) == 3 and args[0] == "memory":
        folder = Path(args[1])
        # The personal folder never gets the work memory.
        if folder == HOME / PROFILES["team"]:
            link_memory(folder, project_of(args[2]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
