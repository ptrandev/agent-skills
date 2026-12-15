# Hooks for Atllas-Inc/codebase, ported from Conductor. Sourced by the herdr-wt-* scripts.
# shellcheck shell=bash

setup() {
  set -e
  yarn install
  ./scripts/build-supporting.sh
  (cd apps/es-ipc && go build -o esipc .)
}

run() {
  yarn run dev
}

run_agents_portal() {
  yarn agents-portal
}
