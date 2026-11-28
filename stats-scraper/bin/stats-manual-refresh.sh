#!/usr/bin/env bash
# "Refresh now" on the dashboard: the free, API-only pulls, then a rebuild.
# Run by bin/dashboard-server.py (POST /refresh), which allows one at a time
# and at most one every 5 minutes. Never the LinkedIn/Substack pull.
#   GitHub traffic   github_traffic.py
#   GoatCounter      goatcounter_recent.py (live counts; one stats API request)
#   Chrome Web Store cws_stats.py pull --force: ignores the daily guard and
#                    records cws.lastForcedRun, so cws.lastRun (the guard's
#                    clock) doesn't move and the 04:00 pull still runs
# The rebuild doesn't commit; the 04:00 job backs the data up once a day.
# Every pull runs even if an earlier one fails, the dashboard is rebuilt with
# whatever succeeded, and the exit code is 1 if any pull failed. Failures are
# printed with "FAILED" so the server can show them on the page.
# Log: ~/.local/state/stats-scraper/logs/manual-YYYY-MM-DD.log
set -uo pipefail
mkdir -p "$HOME/.local/state/stats-scraper"
# The same lock as the hourly and 04:00 jobs: wait for one that's running.
exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
flock -w 300 9 || { echo "FAILED: another stats job held the lock for 5 minutes; try again shortly"; exit 1; }
export STATS_LOCK_HELD=1
export PATH="$HOME/.local/bin:$PATH"
HERE="$(dirname "$(readlink -f "$0")")"
LOG_DIR="$HOME/.local/state/stats-scraper/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/manual-$(date +%Y-%m-%d).log"
rc=0
step() { # name, command...
  local name=$1; shift
  local out
  if out="$("$@" 2>&1)"; then
    printf '%s\n' "$out" >>"$LOG"
  else
    printf '%s\n' "$out" >>"$LOG"
    echo "$name FAILED: $(printf '%s\n' "$out" | grep -v '^\s*$' | tail -1)"
    rc=1
  fi
}
echo "=== manual refresh $(date -Is) ===" >>"$LOG"
step "GitHub traffic" python3 -I "$HERE/../github_traffic.py"
step "GoatCounter" python3 -I "$HERE/../goatcounter_recent.py"
step "Chrome Web Store" python3 -I "$HERE/../cws_stats.py" pull --force
step "Dashboard rebuild" "$HERE/stats-refresh-dashboard.sh" --no-commit
echo "=== done rc=$rc $(date -Is) ===" >>"$LOG"
find "$LOG_DIR" -name 'manual-*.log' -mtime +30 -delete 2>/dev/null || true
exit $rc
