# Hooks for Atllas-Inc/pointsgpt, ported from Conductor. Sourced by the herdr-wt-* scripts.
# shellcheck shell=bash

use_nvm() {
  if [ -s "$HOME/.nvm/nvm.sh" ]; then
    # shellcheck disable=SC1091
    . "$HOME/.nvm/nvm.sh" && nvm use --silent
  fi
}

setup() {
  set -e
  use_nvm
  npm ci
  npm run prepare
  (cd site/web && npm ci)
  (cd admin-site/web && npm ci)
}

run() {
  use_nvm
  (cd site/web && npm run build)
  cd site && npx --yes wrangler@4.134.0 dev --port "$HERDR_PORT" --inspector-port $((HERDR_PORT + 1))
}

archive() {
  use_nvm
  npm run --silent local:down -- --wipe
}
