#!/usr/bin/env bash
# Sum up how DeckHA has been doing, from the system logs.
# Usage: sudo bash soak-report.sh ["2026-01-31 08:00"]   (default: the last 48 hours)
set -euo pipefail

since="${1:-48 hours ago}"
log="$(mktemp)"
trap 'rm -f "$log"' EXIT
journalctl --since "$since" --no-pager -o short-iso >"$log"

count() { grep -cE "$1" "$log" || true; }

echo "DeckHA since $since"
echo "Service restarts: $(count 'deckha\.service: Scheduled restart job')"
echo "Watchdog timeouts: $(count 'deckha\.service: Watchdog timeout')"
echo "Errors: $(count 'deckha\[[0-9]+\]: .*\[(ERROR|CRITICAL)\]')"
echo "Home Assistant lost: $(count 'Home Assistant offline')"
echo "Undervoltage: $(count 'Undervoltage detected')"
echo "USB disconnects: $(count 'USB disconnect')"
echo "Last health lines:"
grep -E 'Health: ' "$log" | tail -3 | sed 's/^/  /' || echo "  none yet"
