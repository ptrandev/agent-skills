# Shared setup for the herdr-* scripts. Source it, do not run it.
# shellcheck shell=bash

HERDR_SETUP_DIR=$(CDPATH= cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/.." && pwd)
HERDR_LOCAL_ENV=${HERDR_LOCAL_ENV:-$HOME/.config/herdr-core/local.env}

if [ -f "$HERDR_LOCAL_ENV" ]; then
  # shellcheck disable=SC1090
  . "$HERDR_LOCAL_ENV"
fi

: "${HERDR_ROLE:=laptop}"                      # laptop or desktop
: "${HERDR_PEER:=}"                            # the other machine, as `hc machine ls` names it
: "${HERDR_SELF_ON_PEER:=}"                    # this machine, as the peer's `hc machine ls` names it
: "${HERDR_BROWSER:=}"                         # this machine's browser, as Claude in Chrome names it
: "${HERDR_PEER_BROWSER:=}"                    # the other machine's browser
: "${HERDR_BACKUP_REPO:=}"                     # owner/name of the private repository for the daily backup
: "${HERDR_GIT_ROOT:=$HOME/Git}"
: "${HERDR_WORKTREES:=$HOME/.herdr/worktrees}"
: "${HERDR_BUSY_FILE:=$HOME/.config/herdr-core/busy}"
: "${HERDR_GAME_PROCESSES:=}"                  # extra Windows process names that mean "gaming"
: "${HERDR_AGENT:=claude}"                     # claude or codex: the default for the orchestrator and workers
: "${HERDR_WORKER_MODEL:=opus}"
: "${HERDR_WORKER_PROFILE:=auto}"              # the Claude login of new workers: auto, ultra, team, or personal
: "${HERDR_ORCHESTRATOR_MODEL:=claude-opus-5-5[1m]}"
: "${HERDR_ORCHESTRATOR_EFFORT:=medium}"       # Claude Code and Codex. It wins over the effort in the settings files

die() {
  echo "$(basename -- "$0"): $*" >&2
  exit 1
}

# A TOML basic string, for codex -c values.
toml_str() {
  local s=$1
  s=${s//\\/\\\\}
  s=${s//\"/\\\"}
  s=${s//$'\n'/\\n}
  s=${s//$'\t'/\\t}
  printf '"%s"' "$s"
}

HERDR_CODEX_MODEL=gpt-6.2-sol

# Print the Codex model for a --model value $1.
# An empty value or a Claude model or tier gives HERDR_CODEX_MODEL, so the Claude default never reaches Codex.
codex_model() {
  case "$1" in
    ""|opus*|sonnet*|haiku*|fable*|claude-*) printf '%s' "$HERDR_CODEX_MODEL" ;;
    *) printf '%s' "$1" ;;
  esac
}

# Fill CODEX_ARGS for a Codex session in folder $1 with effort $2 and model $3.
# Codex must run with --no-daemon, or its commands run outside hc.
# The projects table trusts the folder for this session only, so Codex shows no trust dialog.
codex_args() {
  local cwd=$1 effort=$2 model
  model=$(codex_model "${3:-}")
  CODEX_ARGS=(--no-daemon -m "$model" -c "model_reasoning_effort=\"$effort\""
    --dangerously-bypass-approvals-and-sandbox
    -c "projects={$(toml_str "$cwd")={trust_level=\"trusted\"}}")
}

# Become the program "$@", and give hc the command in RESUME_ARGV. hc runs that command when it
# brings back this terminal after a machine restart or a crash. hc forgets it when the program exits.
# The report is OSC 7577: https://www.superlogical.com/rex/docs/build/program-resume
exec_resumable() {
  local arg argv="" body
  if [ -n "${OSC7577_TOKEN:-}" ]; then
    for arg in "${RESUME_ARGV[@]}"; do
      argv="$argv,$(printf '%s' "$arg" | base64 | tr -d '\n')"
    done
    body="pid=$$:time=$(date +%s):argv=${argv#,}"
    printf '\033]7577;%s:mac=%s\033\\' "$body" "$(printf '%s:%s' "$body" "$OSC7577_TOKEN" | sha256)"
    # The agent and its children must not replace this report.
    unset OSC7577_TOKEN
  fi
  exec "$@"
}

sha256() {
  python3 -c 'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'
}

# Fetch origin in clone $1.
# On WSL, the global credential helper of Git is a Windows program that waits for a click. So GitHub gets the login of gh,
# for this command only. Two fetches of one clone at once fail with "cannot lock ref". So ours take turns, and a second
# try covers the fetch of somebody else.
fetch_origin() {
  local config=()
  if command -v gh >/dev/null; then
    config=(-c credential.https://github.com.helper= -c "credential.https://github.com.helper=!gh auth git-credential")
  fi
  # macOS has no flock command.
  GIT_TERMINAL_PROMPT=0 python3 - "$1" ${config[@]+"${config[@]}"} <<'PY'
import fcntl, subprocess, sys, time
clone, *config = sys.argv[1:]
with open(f"{clone}/.git/herdr-fetch.lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    for wait in (3, 0):
        result = subprocess.run(["git", "-C", clone, *config, "fetch", "--quiet", "origin"], stdin=subprocess.DEVNULL)
        if not result.returncode:
            break
        time.sleep(wait)
sys.exit(result.returncode)
PY
}

# The folder name Herdr's worktree dialog uses for a branch.
branch_slug() {
  printf '%s' "$1" | sed -E 's/[^A-Za-z0-9._-]+/-/g; s/^-+//; s/-+$//'
}

# Expand a leading ~ against a given home folder.
expand_home() {
  case "$1" in
    "~") printf '%s' "$2" ;;
    "~/"*) printf '%s/%s' "$2" "${1#\~/}" ;;
    *) printf '%s' "$1" ;;
  esac
}

# Load a repo's hooks (setup, run, run_<name>, archive) if the repo has a file.
load_repo_hooks() {
  local hooks="$HERDR_SETUP_DIR/repos/$1.sh"
  if [ -f "$hooks" ]; then
    # shellcheck disable=SC1090
    . "$hooks"
    return 0
  fi
  return 1
}

# The repo's name, from any of its checkouts.
repo_name_of() {
  local common
  common=$(git -C "$1" rev-parse --path-format=absolute --git-common-dir) || return 1
  basename -- "$(dirname -- "$common")"
}
