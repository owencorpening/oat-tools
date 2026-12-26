#!/usr/bin/env bash
# Daily VS Code extension stats pull (OAT Cheatsheets: VS Code Marketplace +
# Open VSX), run by stats-vscode.timer at 04:15, after the 04:00 Chrome Web
# Store job. Public APIs, no key, no browser. vscode_stats.py's guard
# (vscode.lastRun, 1 day) makes a second run the same day a no-op.
# No rebuild here: the next hourly rebuild shows the new row, and the 04:00
# job backs up ~/oat-data/stats/vscode/ with the rest.
# A failure goes to failures.log as "vscode pull FAILED", which the
# dashboard's Cheatsheets panel shows, as the Chrome Web Store panel does.
# Log: ~/.local/state/stats-scraper/logs/vscode-YYYY-MM-DD.log
set -uo pipefail
if [ -z "${STATS_LOCK_HELD:-}" ]; then
  mkdir -p "$HOME/.local/state/stats-scraper"
  exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
  flock -w "${STATS_LOCK_WAIT:-1800}" 9 || { # 30 min
    mkdir -p "$HOME/.local/state/stats-scraper/logs"
    echo "[$(date -Is)] vscode pull FAILED: another stats job held the lock" >>"$HOME/.local/state/stats-scraper/logs/failures.log"
    echo "another stats job held the lock too long; giving up" >&2; exit 1; }
  export STATS_LOCK_HELD=1
fi
HERE="$(dirname "$(readlink -f "$0")")"
LOG_DIR="$HOME/.local/state/stats-scraper/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/vscode-$(date +%Y-%m-%d).log"
echo "=== vscode pull $(date -Is) ===" >>"$LOG"
python3 -I "$HERE/../vscode_stats.py" pull >>"$LOG" 2>&1
rc=$?
echo "=== done rc=$rc $(date -Is) ===" >>"$LOG"
if [ $rc -ne 0 ]; then
  echo "[$(date -Is)] vscode pull FAILED rc=$rc — $LOG" >>"$LOG_DIR/failures.log"
  command -v notify-send >/dev/null 2>&1 && notify-send -u critical "VS Code extension stats pull failed" "rc=$rc — see $LOG" 2>/dev/null || true
fi
find "$LOG_DIR" -name 'vscode-*.log' -mtime +120 -delete 2>/dev/null || true
exit $rc
