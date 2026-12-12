#!/usr/bin/env bash
# Keeps gotham-runner running as a background service on this Mac.
# Started by launchd at login (see install-runner-service.sh). It waits until Docker and the
# Gotham container are up, reads the API token from the container (nothing secret is stored on
# disk), then runs gotham-runner. If the runner exits, launchd starts this script again.
set -u

REPO="$(cd "$(dirname "$0")/.." && pwd)"
CONTAINER="${GOTHAM_CONTAINER:-gotham-gotham-1}"
PORT="${GOTHAM_PORT:-8000}"

# launchd gives a minimal PATH: add Docker, Homebrew and the user's bin folder (where copilot lives).
export PATH="/Applications/Docker.app/Contents/Resources/bin:/usr/local/bin:/opt/homebrew/bin:$HOME/.local/bin:/usr/bin:/bin"
export GOTHAM_URL="http://127.0.0.1:${PORT}"
: "${GOTHAM_VAULT:?GOTHAM_VAULT must be set (the install script sets it)}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

token=""
until token="$(docker exec "$CONTAINER" printenv AGENTOS_API_TOKEN 2>/dev/null)" && [ -n "$token" ]; do
  log "waiting for the Gotham container '$CONTAINER' (is Docker Desktop running?)"
  sleep 15
  token=""
done

export GOTHAM_TOKEN="$token"
log "connected to Gotham at $GOTHAM_URL; starting the runner"
exec "$REPO/integrations/gotham-runner"
