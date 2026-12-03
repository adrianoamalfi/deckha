#!/usr/bin/env bash
# Start DeckHA at boot, once there is a configuration file to start with.
# Usage: enable-service.sh <config file>
set -euo pipefail

config="$1"

# Nothing is printed from the file: it holds the real token.
if [[ ! -s "$config" ]]; then
    echo "DeckHA service installed but not enabled: write $config, then run"
    echo "  sudo systemctl enable --now deckha"
    exit 0
fi

systemctl enable deckha.service
# restart, not start: an upgrade must replace the running version
systemctl restart deckha.service
echo "DeckHA service enabled and started (logs: journalctl -u deckha -f)"
if grep -q 'YOUR_LONG_LIVED_ACCESS_TOKEN' "$config"; then
    echo "Next: connect it to Home Assistant from a browser, at the address shown on the deck"
    echo "(http://<this host>:8080)."
fi
