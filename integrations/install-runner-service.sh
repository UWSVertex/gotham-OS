#!/usr/bin/env bash
# Installs the Gotham runner as a macOS login service (LaunchAgent), so it starts at every login
# and restarts if it stops. Run once after installing Gotham:
#
#   integrations/install-runner-service.sh [VAULT_FOLDER]
#
# VAULT_FOLDER defaults to ~/Documents/Documentation/SecondBrain/SecondBrain. Remove the service
# with: integrations/install-runner-service.sh --uninstall
set -eu

LABEL="com.gotham.runner"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/gotham-runner.log"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WRAPPER="$REPO/integrations/gotham-runner-service.sh"
UID_NUM="$(id -u)"

if [ "${1:-}" = "--uninstall" ]; then
  launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed the Gotham runner service."
  exit 0
fi

VAULT="${1:-$HOME/Documents/Documentation/SecondBrain/SecondBrain}"
if [ ! -d "$VAULT" ]; then
  echo "Vault folder not found: $VAULT" >&2
  exit 1
fi
chmod +x "$WRAPPER"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$WRAPPER</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>GOTHAM_VAULT</key>
    <string>$VAULT</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>10</integer>
  <key>StandardOutPath</key>
  <string>$LOG</string>
  <key>StandardErrorPath</key>
  <string>$LOG</string>
</dict>
</plist>
EOF

# Replace any running copy (the service itself, or a runner started by hand).
launchctl bootout "gui/$UID_NUM/$LABEL" 2>/dev/null || true
pkill -f "integrations/gotham_runner.py" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$PLIST"
launchctl kickstart -k "gui/$UID_NUM/$LABEL" 2>/dev/null || true

echo "Installed: $PLIST"
echo "Vault: $VAULT"
echo "Log: $LOG"
echo "It starts at every login. Check it with: tail -f \"$LOG\""
