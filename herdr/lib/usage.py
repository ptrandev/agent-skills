#!/usr/bin/env python3
"""Read the limits of the Claude logins and of the ChatGPT plan. The use order is team, ultra, ChatGPT.

  herdr-claude-usage [PROFILE]          JSON: used_percentage, resets_at, session_percentage, session_resets_at.
                                        The default is ultra.
  herdr-claude-usage --text [PROFILE]   one line with the plan, or "unknown"
  herdr-claude-usage --text all         one line for each login, and one for the ChatGPT plan
  herdr-claude-usage --pick             the work login for a new worker. The reason goes to stderr. Exit 3: both are full.
  herdr-claude-usage --codex-room       exit 0 when Codex can work without paid credits, else 3
  herdr-claude-usage --codex-room tests the same for a test run, which leaves half of the plan for real work
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from profiles import PROFILES, name_of


# Claude Code changes the middle fields between releases, for example "· day 4 of 7".
# Match the percent and the reset field, and ignore any other field.
WEEKLY = re.compile(r"^Current week \(all models\): ([0-9]+(?:\.[0-9]+)?)% used((?: · [^\n]*)?)$", re.MULTILINE)
SESSION = re.compile(r"^Current session: ([0-9]+(?:\.[0-9]+)?)% used([^\n]*)$", re.MULTILINE)
# Everyone uses team, then ultra, then ChatGPT (Phillip, 29 Dec 2026). At these values a login is full for new work.
PICK_ORDER = ("team", "ultra")
WEEK_FULL = 95
# Only ultra has Claude in Chrome and Google Calendar. A session that must use ultra takes the rest of its week.
ULTRA_WEEK_FULL = 90
SESSION_FULL = 90
# Replays and judges of 28 Dec 2026 took the whole week of the ChatGPT plan in 13.5 hours, and then paid credits.
TESTS_FULL = 50
# A live session leaves its login a little later, because a move costs it its conversation.
SESSION_LEAVE = 95
RESET_IS_NEAR = 30 * 60
# A session goes back to a better login only with this much room, so that it does not leave again soon.
WEEK_MARGIN = 10
SESSION_CLEAR = 70
CACHE = Path.home() / ".cache/herdr"
CACHE_SECONDS = 600
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
RESET = re.compile(r"^resets (.+) \(([^()]+)\)$")
# "Dec 23, 3pm", "Dec 23 at 10am", "Jan 2, 3:12pm", "Jan 3, 2027, 4am", or a time alone when the reset is less than a day away.
WHEN = re.compile(
    r"^(?:([A-Z][a-z]{2}) ([0-9]{1,2})(?:, ([0-9]{4}))?(?:,| at) )?([0-9]{1,2})(?::([0-9]{2}))? ?([ap]m)$", re.IGNORECASE
)


def parse_reset(text, now):
    """Return the reset as an aware UTC datetime, or None when the text does not parse."""
    match = RESET.match(text)
    when = WHEN.match(match[1].strip()) if match else None
    if not when:
        return None
    try:
        zone = ZoneInfo(match[2].strip())
    except (ValueError, ZoneInfoNotFoundError):
        return None
    month, day, year, hour, minute, half = when.groups()
    local_now = now.astimezone(zone)
    # Parse by hand, because strptime reads month names and am/pm from the locale.
    try:
        hour, minute = int(hour), int(minute or 0)
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower() == "pm" else 0)
        date = (int(year or local_now.year), MONTHS.index(month.lower()) + 1, int(day)) if month else \
            (local_now.year, local_now.month, local_now.day)
        reset = datetime(*date, hour, minute, tzinfo=zone)
    except ValueError:
        return None
    if not month and reset <= local_now:
        reset += timedelta(days=1)
    # Some releases omit the year, including across New Year's Day.
    if month and not year and (local_now - reset).days > 7:
        reset = reset.replace(year=local_now.year + 1)
    return reset.astimezone(timezone.utc)


def parse_usage(output, now):
    # /usage is a built-in command. Its output arrives as an assistant text event.
    for line in output.splitlines():
        event = json.loads(line)
        if event.get("type") != "assistant":
            continue
        for part in event.get("message", {}).get("content", []):
            match = WEEKLY.search(part.get("text", ""))
            if not match:
                continue
            percent = float(match[1])
            resets = [field for field in match[2].split(" · ") if field.startswith("resets ")]
            if not 0 <= percent <= 100 or len(resets) > 1 or (not resets and percent != 0):
                continue
            reset = None
            if resets:
                reset = parse_reset(resets[0].strip(), now)
                if reset is None or not 0 < (reset - now).total_seconds() <= 8 * 86400:
                    continue
            return {"used_percentage": percent, "resets_at": int(reset.timestamp()) if reset else None}
    raise ValueError("weekly plan usage is unavailable")


def read_usage(profile):
    """Return (plan, usage). The usage is None when Claude Code does not show it."""
    env = {
        key: value for key, value in os.environ.items()
        if key not in {"CLAUDECODE", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"}
    }
    env.update(CLAUDE_CONFIG_DIR=str(Path.home() / PROFILES[profile]), TZ="UTC", LC_ALL="C.UTF-8")
    plan = None
    try:
        with tempfile.TemporaryDirectory(prefix="herdr-usage-") as cwd:
            def claude(*args):
                return subprocess.run(["claude", *args], env=env, cwd=cwd, stdin=subprocess.DEVNULL, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45, check=True).stdout
            result = claude("--print", "--restricted", "--tools", "", "--no-session-persistence",
                            "--output-format", "stream-json", "--verbose", "/usage")
            usage = parse_usage(result, datetime.now(timezone.utc))
            usage["session_percentage"], usage["session_resets_at"] = session_window(result, datetime.now(timezone.utc))
            try:
                plan = json.loads(claude("auth", "status")).get("subscriptionType")
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
            return plan, usage
    except (OSError, subprocess.SubprocessError, ValueError):
        return plan, None


def session_window(output, now):
    """The use of the 5-hour window and its reset, or None. Claude Code omits the line when no window is open."""
    texts = [part.get("text", "") for event in map(json.loads, output.splitlines()) if event.get("type") == "assistant"
             for part in event.get("message", {}).get("content", [])]
    match = SESSION.search("\n".join(texts))
    if not match:
        return 0, None
    reset = next((field for field in match[2].split(" · ") if field.startswith("resets ")), "")
    reset = parse_reset(reset.strip(), now)
    return float(match[1]), int(reset.timestamp()) if reset else None


def recent_usage(profile, seconds=CACHE_SECONDS):
    """The usage, at most 10 minutes old, or `seconds`. A cached reading ends at each reset."""
    path, now = CACHE / f"claude-usage-{profile}.json", time.time()
    try:
        saved = json.loads(path.read_text())
        if 0 <= now - saved["at"] < seconds and all(
                now < (saved["usage"][reset] or now + 1) for reset in ("resets_at", "session_resets_at")):
            return saved["usage"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    usage = read_usage(profile)[1]
    if usage:
        CACHE.mkdir(parents=True, exist_ok=True)
        new = path.with_name(f"{path.name}.{os.getpid()}")
        new.write_text(json.dumps({"at": now, "usage": usage}))
        new.replace(path)
    return usage


def week_full(profile):
    return ULTRA_WEEK_FULL if profile == "ultra" else WEEK_FULL


def has_room(usage, profile="ultra"):
    """True when new work can start on this login."""
    return usage["used_percentage"] < week_full(profile) and usage["session_percentage"] < SESSION_FULL


def has_clear_room(usage, profile):
    """True when a session can go back to this login."""
    return usage["used_percentage"] < week_full(profile) - WEEK_MARGIN and usage["session_percentage"] < SESSION_CLEAR


def must_leave(usage, profile, now):
    """True when a live session must leave this login before the limit stops it. A session that a limit stopped does not
    ask this: it moves at once, also when the reset is near."""
    reset = usage.get("session_resets_at")
    return usage["used_percentage"] >= week_full(profile) or (
        usage["session_percentage"] >= SESSION_LEAVE and (reset is None or reset - now > RESET_IS_NEAR))


def codex_room(full=WEEK_FULL):
    """Return (True or False, the reason). False also when the limit cannot be read, because Codex then
    can use paid credits: it takes them without a question when the ChatGPT plan is full."""
    env = {key: value for key, value in os.environ.items() if key != "OPENAI_API_KEY"}
    requests = [
        {"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "herdr", "version": "1"}}},
        {"method": "initialized"},
        {"id": 1, "method": "account/rateLimits/read"},
    ]
    try:
        with subprocess.Popen(["codex", "app-server"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True) as server:
            stop = threading.Timer(20, server.kill)
            stop.start()
            try:
                server.stdin.write("".join(json.dumps(request) + "\n" for request in requests))
                server.stdin.flush()
                answers = (json.loads(line) for line in server.stdout)
                result = next(answer for answer in answers if answer.get("id") == 1)["result"]
            finally:
                stop.cancel()
                server.kill()
        limits = result["rateLimits"]
        windows = [window for window in (limits["primary"], limits.get("secondary")) if window]
        used = max(window["usedPercent"] for window in windows)
        room = result["ordinaryUsageAllowed"] is True and not limits.get("rateLimitReachedType") and used < full
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return False, "chatgpt: the limit cannot be read"
    return room, f"chatgpt: {used:g}% of the plan used{'' if room else ' (full)' if full == WEEK_FULL else f' (test runs stop at {full}%)'}"


def tests_room():
    """codex_room for a test run. A replay starts the CLI for each case, so one answer serves for a minute."""
    path = CACHE / "codex-tests-room.json"
    try:
        kept = json.loads(path.read_text())
        if 0 <= time.time() - kept["at"] < 60:
            return kept["room"], kept["reason"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    room, reason = codex_room(TESTS_FULL)
    CACHE.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(f".{os.getpid()}")
    new.write_text(json.dumps({"at": time.time(), "room": room, "reason": reason}))
    new.replace(path)
    return room, reason


def pick():
    full = []
    for profile in PICK_ORDER:
        usage = recent_usage(profile)
        fact = f"{profile}: week {usage['used_percentage']:g}%, 5-hour window {usage['session_percentage']:g}%" \
            if usage else f"{profile}: the limit cannot be read"
        if not usage or has_room(usage, profile):
            print("; ".join([*full, fact]), file=sys.stderr)
            print(profile)
            return 0
        full.append(f"{fact} (full)")
    print("; ".join(full), file=sys.stderr)
    return 3


def main():
    args = sys.argv[1:]
    if args == ["--pick"]:
        return pick()
    if args in (["--codex-room"], ["--codex-room", "tests"]):
        room, reason = tests_room() if args[1:] else codex_room()
        print(reason)
        return 0 if room else 3
    text = "--text" in args
    names = [arg for arg in args if arg != "--text"] or ["ultra"]
    profiles = list(PROFILES) if text and names == ["all"] else [name_of(name) for name in names]
    if len(names) != 1 or not all(profiles):
        print(f"usage: herdr-claude-usage [--text] [{'|'.join(PROFILES)}], or --text all", file=sys.stderr)
        return 2
    failed = False
    for profile in profiles:
        plan, usage = read_usage(profile)
        failed = failed or usage is None
        if not text:
            if usage:
                print(json.dumps(usage))
        elif usage:
            reset = datetime.fromtimestamp(usage["resets_at"]).astimezone().strftime(", resets %a %d %b %H:%M %Z") \
                if usage["resets_at"] else ""
            print(f"{profile} (plan: {plan or 'unknown'}): {usage['used_percentage']:g}% of the week used{reset}, "
                  f"{usage['session_percentage']:g}% of the 5-hour window")
        else:
            print(f"{profile}: unknown")
    if text and names == ["all"]:
        print(codex_room()[1])
    if failed:
        print("herdr-claude-usage: weekly plan usage is unavailable", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
