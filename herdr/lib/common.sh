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
: "${HERDR_GIT_ROOT:=$HOME/Git}"
: "${HERDR_WORKTREES:=$HOME/.herdr/worktrees}"
: "${HERDR_BUSY_FILE:=$HOME/.config/herdr-core/busy}"
: "${HERDR_GAME_PROCESSES:=}"                  # extra Windows process names that mean "gaming"
: "${HERDR_AGENT:=claude}"                     # claude or codex: the default for the orchestrator and workers
: "${HERDR_WORKER_MODEL:=opus}"
: "${HERDR_ORCHESTRATOR_MODEL:=claude-opus-5-5[1m]}"
# The Codex model for each Claude tier.
: "${HERDR_CODEX_OPUS:=gpt-6.2-astra}"
: "${HERDR_CODEX_SONNET:=gpt-6.2-sol}"
: "${HERDR_CODEX_HAIKU:=gpt-6-luna}"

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

# Fill the array CODEX_ARGS with the Codex options for a session in folder $1, with Claude
# model $2 and Claude effort $3. Codex must run with --no-daemon, or its commands run outside hc.
# The projects table trusts the folder for this session only, so Codex shows no trust dialog.
codex_args() {
  local cwd=$1 model=$2 effort=$3
  case "$model" in
    opus|fable|claude-opus*|claude-fable*) model=$HERDR_CODEX_OPUS ;;
    sonnet|claude-sonnet*) model=$HERDR_CODEX_SONNET ;;
    haiku|claude-haiku*) model=$HERDR_CODEX_HAIKU ;;
  esac
  case "$effort" in
    low|medium|high|xhigh|max) ;;
    *) die "effort '$effort' has no Codex equivalent" ;;
  esac
  CODEX_ARGS=(--no-daemon -m "$model" -c "model_reasoning_effort=\"$effort\""
    --dangerously-bypass-approvals-and-sandbox
    -c "projects={$(toml_str "$cwd")={trust_level=\"trusted\"}}")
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
