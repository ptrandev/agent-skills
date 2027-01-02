#!/usr/bin/env bash
# The part of herdr-worker that runs inside the worker's terminal. bin/herdr-worker calls it.
#   --in-terminal claude|codex COMMAND... MESSAGE   start the worker
#   --resume                                        start it again after hc lost the terminal
#   --save-session                                  the agent's session-start hook, with JSON on stdin
# ~/.herdr/workers/<terminal id>/ holds what a resume needs, because hc forgets the first command:
# agent, command, message (the first message), and session (the session id and transcript path).
set -euo pipefail
. "$(dirname -- "$(readlink -f -- "$0")")/common.sh"

worker="$HERDR_SETUP_DIR/bin/herdr-worker"
workers="$HOME/.herdr/workers"
dir="$workers/${HC_TERMINAL_ID:?run this in an hc terminal}"

restarted="Herdr restarted this session because its terminal was lost, for example in a machine restart. \
Your conversation, task, mode, and parent are the same. Processes, dev servers, monitors, and subagents \
from before the restart are gone. Read .context/handoff.md and git status, start again what you still \
need, and continue the task. If you already reported the result, or you wait for an answer, change \
nothing and wait."

# Become the agent. It continues its session when it has a transcript. Otherwise it gets its first message.
launch() {
  local agent session="" transcript="" hook command=() arg
  agent=$(cat "$dir/agent")
  while IFS= read -r -d '' arg; do command+=("$arg"); done <"$dir/command"
  if [ -s "$dir/session" ]; then
    { read -r session; read -r transcript; } <"$dir/session"
  fi
  [ -s "$transcript" ] || session=""

  # The hook also runs after /clear and /resume, so the saved session is always the current one.
  hook=$(printf '%q --save-session' "$worker")
  if [ "$agent" = codex ]; then
    command+=(--dangerously-bypass-hook-trust
      -c "hooks={SessionStart=[{hooks=[{type=\"command\",command=$(toml_str "$hook")}]}]}")
    [ -z "$session" ] || command+=(resume "$session")
  else
    command+=(--settings "$(python3 -c 'import json, sys
print(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": sys.argv[1]}]}]}}))' "$hook")")
    [ -z "$session" ] || command+=(--resume "$session")
  fi

  # Agents open no personal folder except ~/Downloads. t3/README.md, "Closed folders", owns the reason.
  if [ -x "$HOME/.local/bin/agent-fence" ]; then
    command=("$HOME/.local/bin/agent-fence" "${command[@]}")
  fi

  RESUME_ARGV=("$worker" --resume)
  if [ -n "$session" ]; then
    exec_resumable "${command[@]}" "$restarted"
  fi
  exec_resumable "${command[@]}" "$(cat "$dir/message")"
}

umask 077
case "${1:-}" in
  --in-terminal)
    [ "$#" -ge 4 ] || die "usage: herdr-worker --in-terminal AGENT COMMAND... MESSAGE"
    mkdir -p "$workers"
    find "$workers" -mindepth 1 -maxdepth 1 -type d -mtime +90 -exec rm -rf {} +
    rm -rf "$dir"
    mkdir "$dir"
    printf '%s\n' "$2" >"$dir/agent"
    printf '%s' "${!#}" >"$dir/message"
    printf '%s\0' "${@:3:$#-3}" >"$dir/command"
    # The work logins share one memory. A failure here must not stop the worker.
    if [ "$3" = env ]; then
      python3 "$HERDR_SETUP_DIR/lib/profiles.py" memory "${4#CLAUDE_CONFIG_DIR=}" "$PWD" || true
    fi
    launch
    ;;
  --resume)
    [ -s "$dir/command" ] || die "$dir holds no worker to resume"
    launch
    ;;
  --save-session)
    session=$(python3 -c 'import json, sys
event = json.load(sys.stdin)
print(event["session_id"], event["transcript_path"], sep="\n")')
    printf '%s\n' "$session" >"$dir/session.new"
    mv "$dir/session.new" "$dir/session"
    ;;
esac
