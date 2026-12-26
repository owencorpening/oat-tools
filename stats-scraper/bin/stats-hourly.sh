#!/usr/bin/env bash
# Hourly refresh of the free, API-only sources, then a dashboard rebuild.
# Run by stats-hourly.timer. No browser, no Claude usage:
#   GitHub traffic   github_traffic.py (gh API, ~220 calls of the 5,000/hour limit)
#   GoatCounter      goatcounter_recent.py (stats API, 1 request; the full
#                    pageview export stays in oat-analytics' daily CI, because
#                    GoatCounter allows only one export an hour)
#   GoatCounter refs goatcounter_refs.py (referrers today + 7 days, campaigns;
#                    3 stats API requests)
#   Kit              kit_stats.py (newsletter subscribers, API v4, 4 requests)
#   Stripe           stripe_stats.py (Ghost Tracker charges, read-only key)
#   Ghost Tracker    ghost_tracker_stats.py (usage counts from its Web App's
#                    token-guarded stats endpoint, 1 request)
#   Buy Me a Coffee  bmc_stats.py (the bmc-webhook Worker's ledger, 1 request)
#   LinkedIn         linkedin_exports.py import: moves LinkedIn analytics
#                    exports Owen downloaded from ~/Downloads into
#                    ~/oat-data/stats/linkedin/ (no network; nothing touches
#                    LinkedIn), and alerts once when the newest is 7+ days old
# The rebuild doesn't commit; the 04:00 job backs the data up once a day.
# Every step runs even if an earlier one fails. The exit code is then 1, and
# one line in failures.log names the steps.
# Logs: ~/.local/state/stats-scraper/logs/hourly-YYYY-MM-DD.log
set -uo pipefail
# One stats job at a time (hourly and 04:00 can meet): a shared lock, taken
# once per process tree (stats-hourly.sh takes it before calling this).
if [ -z "${STATS_LOCK_HELD:-}" ]; then
  mkdir -p "$HOME/.local/state/stats-scraper"
  exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
  flock -w "${STATS_LOCK_WAIT:-1800}" 9 || { # 30 min
    mkdir -p "$HOME/.local/state/stats-scraper/logs"
    echo "[$(date -Is)] hourly FAILED: another stats job held the lock" >>"$HOME/.local/state/stats-scraper/logs/failures.log"
    echo "another stats job held the lock too long; giving up" >&2; exit 1; }
  export STATS_LOCK_HELD=1
fi
export PATH="$HOME/.local/bin:$PATH"
HERE="$(dirname "$(readlink -f "$0")")"
LOG_DIR="$HOME/.local/state/stats-scraper/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/hourly-$(date +%Y-%m-%d).log"
rc=0
names=""
failed() { echo "$1 FAILED"; names="${names:+$names, }$1"; rc=1; }
{
  echo "=== hourly $(date -Is) ==="
  python3 -I "$HERE/../github_traffic.py" || failed "github traffic"
  python3 -I "$HERE/../goatcounter_recent.py" || failed "goatcounter"
  python3 -I "$HERE/../goatcounter_refs.py" || failed "goatcounter refs"
  python3 -I "$HERE/../kit_stats.py" || failed "kit"
  # Site comments waiting: never fails the job (a missing token or an error is logged once and shows on the tile).
  python3 -I "$HERE/../comments_stats.py" || failed "comments"
  python3 -I "$HERE/../stripe_stats.py" || failed "stripe"
  python3 -I "$HERE/../ghost_tracker_stats.py" || failed "ghost tracker"
  python3 -I "$HERE/../bmc_stats.py" || failed "bmc"
  python3 -I "$HERE/../fallacy_stats.py" worker || failed "fallacy worker"
  python3 -I "$HERE/../linkedin_exports.py" import || failed "linkedin exports"
} >>"$LOG" 2>&1
# One line for the run, and no pop-up: a source that is down for a day would give 24.
[ -n "$names" ] && echo "[$(date -Is)] hourly FAILED: $names — $LOG" >>"$LOG_DIR/failures.log"
"$HERE/stats-refresh-dashboard.sh" --no-commit || rc=1   # it logs its own failure
echo "=== done rc=$rc $(date -Is) ===" >>"$LOG"
find "$LOG_DIR" -name 'hourly-*.log' -mtime +30 -delete 2>/dev/null || true
exit $rc
