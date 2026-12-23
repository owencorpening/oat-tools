#!/usr/bin/env bash
# "Refresh now" on the dashboard: the free, API-only pulls, then a rebuild.
# bin/dashboard-server.py (POST /refresh) runs it once per step (--step NAME)
# in a background job, the pull steps at once and the rebuild after them,
# holding the stats lock itself, so the
# page can show each step's progress; it allows one refresh at a time and at
# most one every 5 minutes. With no arguments it runs every step in order
# (for use from a terminal). Never the Substack pull, and nothing here
# touches LinkedIn: its numbers come from exports Owen downloads by hand.
#   --step github|goatcounter|refs|kit|comments|stripe|gt|bmc|cws|vscode|fdworker|fdpypi|linkedin|rebuild   run just that step
#   --list   print each step as "key<TAB>name" and run nothing; the server
#            reads it at every refresh, so a new step shows up after a git
#            pull without restarting the server
#   GitHub traffic   github_traffic.py
#   GoatCounter      goatcounter_recent.py --require-key (live counts; one
#                    stats API request; a missing key counts as a failure)
#   Referrers        goatcounter_refs.py --require-key (referrers today and
#                    7 days, campaigns; 3 stats API requests)
#   Kit              kit_stats.py --require-key (newsletter subscribers; a
#                    missing key counts as a failure)
#   Site comments    comments_stats.py --strict (how many wait for approval,
#                    from the comments Worker; a missing token file or an
#                    error counts as a failure here, never in the hourly job)
#   Stripe           stripe_stats.py --require-key (Ghost Tracker charges,
#                    read-only key; a missing key counts as a failure)
#   Ghost Tracker    ghost_tracker_stats.py --require-token (usage counts
#                    from its Web App's stats endpoint; a missing token file
#                    or config counts as a failure)
#   Buy Me a Coffee  bmc_stats.py --require-key (the bmc-webhook Worker's
#                    ledger; a missing read token counts as a failure)
#   Chrome Web Store cws_stats.py pull --force: ignores the daily guard and
#                    records cws.lastForcedRun, so cws.lastRun (the guard's
#                    clock) doesn't move and the 04:00 pull still runs
#   VS Code stores   vscode_stats.py pull --force: Marketplace + Open VSX
#                    counts for OAT Cheatsheets; same forced-pull rule
#                    (vscode.lastForcedRun), so the 04:15 pull still runs
#   Fallacy Detector fallacy_stats.py worker --require-token: the Worker's
#     (Worker)       /stats; a missing token file counts as a failure
#   Fallacy Detector fallacy_stats.py pypi --force: pypistats + pypi.org;
#     (PyPI)         same forced-pull rule (pypi.lastForcedRun), so the 04:20
#                    pull still runs
#   LinkedIn exports linkedin_exports.py import: picks up exports from
#                    ~/Downloads (no network)
# The rebuild doesn't commit; the 04:00 job backs the data up once a day.
# Every pull runs even if an earlier one fails, the dashboard is rebuilt with
# whatever succeeded, and the exit code is 1 if any pull failed. Failures are
# printed with "FAILED" so the server can show them on the page.
# Log: ~/.local/state/stats-scraper/logs/manual-YYYY-MM-DD.log
set -uo pipefail
ONLY=""; LIST=""
case "${1:-}" in
  "") ;;
  --list) LIST=1 ;;
  --step) ONLY="${2:-}"
    case "$ONLY" in github|goatcounter|refs|kit|comments|stripe|gt|bmc|cws|vscode|fdworker|fdpypi|linkedin|rebuild) ;; *) echo "usage: $0 [--step github|goatcounter|refs|kit|comments|stripe|gt|bmc|cws|vscode|fdworker|fdpypi|linkedin|rebuild]" >&2; exit 2 ;; esac ;;
  *) echo "usage: $0 [--step github|goatcounter|refs|kit|comments|stripe|gt|bmc|cws|vscode|fdworker|fdpypi|linkedin|rebuild]" >&2; exit 2 ;;
esac
[ -z "$LIST" ] && mkdir -p "$HOME/.local/state/stats-scraper"
# The same lock as the hourly and 04:00 jobs: wait for one that's running.
# The dashboard server takes it once for the whole job and sets STATS_LOCK_HELD.
if [ -z "${STATS_LOCK_HELD:-}" ] && [ -z "$LIST" ]; then
  exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
  flock -w 300 9 || { echo "FAILED: another stats job held the lock for 5 minutes; try again shortly"; exit 1; }
  export STATS_LOCK_HELD=1
fi
export PATH="$HOME/.local/bin:$PATH"
HERE="$(dirname "$(readlink -f "$0")")"
LOG_DIR="$HOME/.local/state/stats-scraper/logs"; [ -z "$LIST" ] && mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/manual-$(date +%Y-%m-%d).log"
rc=0
step() { # key, name, command...
  local key=$1 name=$2; shift 2
  if [ -n "$LIST" ]; then printf '%s\t%s\n' "$key" "$name"; return 0; fi
  [ -n "$ONLY" ] && [ "$ONLY" != "$key" ] && return 0
  local out
  if out="$("$@" 2>&1)"; then
    printf '%s\n' "$out" >>"$LOG"
  else
    printf '%s\n' "$out" >>"$LOG"
    echo "$name FAILED: $(printf '%s\n' "$out" | grep -v '^\s*$' | tail -1)"
    rc=1
  fi
}
[ -z "$LIST" ] && echo "=== manual refresh${ONLY:+ step $ONLY} $(date -Is) ===" >>"$LOG"
step github "GitHub traffic" python3 -I "$HERE/../github_traffic.py"
step goatcounter "GoatCounter" python3 -I "$HERE/../goatcounter_recent.py" --require-key
step refs "Site referrers" python3 -I "$HERE/../goatcounter_refs.py" --require-key
step kit "Newsletter (Kit)" python3 -I "$HERE/../kit_stats.py" --require-key
step comments "Site comments" python3 -I "$HERE/../comments_stats.py" --strict
step stripe "Money (Stripe)" python3 -I "$HERE/../stripe_stats.py" --require-key
step gt "Ghost Tracker usage" python3 -I "$HERE/../ghost_tracker_stats.py" --require-token
step bmc "Money (Buy Me a Coffee)" python3 -I "$HERE/../bmc_stats.py" --require-key
step cws "Chrome Web Store" python3 -I "$HERE/../cws_stats.py" pull --force
step vscode "Cheatsheets (VS Code stores)" python3 -I "$HERE/../vscode_stats.py" pull --force
step fdworker "Fallacy Detector (Worker)" python3 -I "$HERE/../fallacy_stats.py" worker --require-token
step fdpypi "Fallacy Detector (PyPI)" python3 -I "$HERE/../fallacy_stats.py" pypi --force
step linkedin "LinkedIn exports" python3 -I "$HERE/../linkedin_exports.py" import
step rebuild "Dashboard rebuild" "$HERE/stats-refresh-dashboard.sh" --no-commit
[ -n "$LIST" ] && exit 0
echo "=== done rc=$rc $(date -Is) ===" >>"$LOG"
find "$LOG_DIR" -name 'manual-*.log' -mtime +30 -delete 2>/dev/null || true
exit $rc
