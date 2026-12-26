#!/usr/bin/env bash
# Daily Fallacy Detector PyPI pull (pypistats downloads + the pypi.org
# version), run by stats-fallacy-pypi.timer at 04:20, after the 04:15 VS Code
# job. Public APIs, no key, no browser. pull_guard's pypi clock
# (pypi.lastRun, 1 day) makes a second run the same day a no-op.
# No rebuild here: the next hourly rebuild shows the new row, and the 04:00
# job backs up ~/oat-data/stats/fallacy/ with the rest.
# A failure goes to failures.log as "fallacy pypi FAILED", which the
# dashboard's Fallacy Detector panel shows.
# Log: ~/.local/state/stats-scraper/logs/fallacy-pypi-YYYY-MM-DD.log
set -uo pipefail
if [ -z "${STATS_LOCK_HELD:-}" ]; then
  mkdir -p "$HOME/.local/state/stats-scraper"
  exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
  flock -w "${STATS_LOCK_WAIT:-1800}" 9 || { # 30 min
    mkdir -p "$HOME/.local/state/stats-scraper/logs"
    echo "[$(date -Is)] fallacy pypi FAILED: another stats job held the lock" >>"$HOME/.local/state/stats-scraper/logs/failures.log"
    echo "another stats job held the lock too long; giving up" >&2; exit 1; }
  export STATS_LOCK_HELD=1
fi
HERE="$(dirname "$(readlink -f "$0")")"
LOG_DIR="$HOME/.local/state/stats-scraper/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/fallacy-pypi-$(date +%Y-%m-%d).log"
echo "=== fallacy pypi pull $(date -Is) ===" >>"$LOG"
python3 -I "$HERE/../fallacy_stats.py" pypi >>"$LOG" 2>&1
rc=$?
echo "=== done rc=$rc $(date -Is) ===" >>"$LOG"
if [ $rc -ne 0 ]; then
  echo "[$(date -Is)] fallacy pypi FAILED rc=$rc — $LOG" >>"$LOG_DIR/failures.log"
  command -v notify-send >/dev/null 2>&1 && notify-send -u critical "Fallacy Detector PyPI pull failed" "rc=$rc — see $LOG" 2>/dev/null || true
fi
find "$LOG_DIR" -name 'fallacy-pypi-*.log' -mtime +120 -delete 2>/dev/null || true
exit $rc
