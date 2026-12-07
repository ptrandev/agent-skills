# Hooks for Atllas-Inc/neema-simple-hyzl, ported from Conductor. Sourced by the herdr-wt-* scripts.
# shellcheck shell=bash

setup() {
  set -e
  npm --prefix web ci
  npm --prefix voice-control ci
}
