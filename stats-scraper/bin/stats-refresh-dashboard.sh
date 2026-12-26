#!/usr/bin/env bash
# Rebuild ~/oat-data/stats/dashboard.html from the latest CSVs and commit the
# data it's built from.
# No scraping — safe to run nightly. Freshens the OAT-site pageviews from
# oat-analytics' remote (read-only) first. Generation is deterministic (keyed
# on "data through" dates, not wall-clock), so it commits only when the data
# actually changed. Called by the nightly dashboard timer and at the end of
# the weekly stats pull. Lives in oat-tools/stats-scraper/bin; the systemd unit
# ~/.config/systemd/user/stats-dashboard.service runs it from there.
#
# Callers:
#   stats-dashboard.timer (04:00)   --with-cws   pull Chrome Web Store (daily,
#                                                guarded), rebuild, commit
#   stats-hourly.timer              --no-commit  rebuild only; the 04:00 run
#                                                backs it up once a day
#   stats-weekly-pull.sh (Sun)      (no flags)   rebuild, commit
# It also backs up ~/oat-data/stats/linkedin/ (the LinkedIn exports Owen
# downloads, picked up hourly by linkedin_exports.py).
set -uo pipefail
WITH_CWS=0; COMMIT=1; RC=0
for arg in "$@"; do
  case "$arg" in
    --with-cws) WITH_CWS=1 ;;
    --no-commit) COMMIT=0 ;;
    *) echo "usage: $0 [--with-cws] [--no-commit]" >&2; exit 2 ;;
  esac
done
# One stats job at a time (hourly and 04:00 can meet): a shared lock, taken
# once per process tree (stats-hourly.sh takes it before calling this).
if [ -z "${STATS_LOCK_HELD:-}" ]; then
  mkdir -p "$HOME/.local/state/stats-scraper"
  exec 9>"$HOME/.local/state/stats-scraper/stats.lock"
  flock -w "${STATS_LOCK_WAIT:-1800}" 9 || { # 30 min
    mkdir -p "$HOME/.local/state/stats-scraper/logs"
    echo "[$(date -Is)] dashboard rebuild FAILED: another stats job held the lock" >>"$HOME/.local/state/stats-scraper/logs/failures.log"
    echo "another stats job held the lock too long; giving up" >&2; exit 1; }
  export STATS_LOCK_HELD=1
fi
export NVM_DIR="$HOME/.nvm"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null 2>&1
export PATH="$HOME/.local/bin:$PATH"

LOG_DIR="$HOME/.local/state/stats-scraper/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/dashboard-$(date +%Y-%m-%d).log"

{
  echo "=== dashboard refresh $(date -Is) ${*:-} ==="
  if [ $WITH_CWS = 1 ]; then
    # Chrome Web Store: official API, daily. pull_guard.py (1 day) makes this
    # a no-op if it already pulled today (e.g. Sunday's 03:00 weekly job).
    python3 -I "$HOME/dev/oat-tools/stats-scraper/cws_stats.py"
    cws_rc=$?
    if [ $cws_rc -ne 0 ]; then
      RC=1   # finish the rebuild and backup, but report failure to systemd
      echo "[$(date -Is)] cws pull FAILED rc=$cws_rc — $LOG" >>"$LOG_DIR/failures.log"
      command -v notify-send >/dev/null 2>&1 && notify-send -u critical "Chrome Web Store stats pull failed" "rc=$cws_rc — see $LOG" 2>/dev/null || true
    fi
  fi
  PV_TMP="$(mktemp 2>/dev/null)" || PV_TMP=""
  ST_TMP="$(mktemp 2>/dev/null)" || ST_TMP=""
  # The site export: origin/main of the oat-analytics clone, fetched now. A
  # failed fetch (GitHub answered 503 on Dec 18) still reads origin/main as of
  # the last good fetch, at most an hour behind: before Dec 22 it fell back to
  # the clone's working tree, which nothing pulls (stuck at Dec 10).
  PV_SRC=remote
  if ! git -C "$HOME/dev/oat-analytics" fetch -q origin main; then
    PV_SRC=remote-cached
    echo "WARN: couldn't fetch oat-analytics; using origin/main as last fetched"
  fi
  if [ -n "$PV_TMP" ] && [ -n "$ST_TMP" ] \
     && git -C "$HOME/dev/oat-analytics" show origin/main:data/pageviews.csv >"$PV_TMP" 2>/dev/null \
     && git -C "$HOME/dev/oat-analytics" show origin/main:data/state.json >"$ST_TMP" 2>/dev/null \
     && [ -s "$PV_TMP" ] && [ -s "$ST_TMP" ]; then
    export OAT_PAGEVIEWS="$PV_TMP" OAT_PAGEVIEWS_STATE="$ST_TMP" OAT_PAGEVIEWS_SOURCE="$PV_SRC"
  else
    echo "WARN: couldn't read oat-analytics origin/main; the site panel uses the local clone and says so"
  fi
  python3 -I "$HOME/dev/oat-tools/stats-scraper/bin/build-dashboard.py"
  build_rc=$?
  if [ $build_rc -ne 0 ]; then
    RC=1   # the page still shows the old numbers
    echo "[$(date -Is)] dashboard rebuild FAILED rc=$build_rc — $LOG" >>"$LOG_DIR/failures.log"
  elif [ $COMMIT = 1 ]; then
    # Back up the GitHub traffic CSVs (written by the nightly
    # github_traffic.py) and the Chrome Web Store numbers (cws/, written by
    # cws_stats.py) and the VS Code store counts (vscode/, written by
    # vscode_stats.py at 04:15, so this run backs up yesterday's row and
    # earlier): nothing else commits them. dashboard.html isn't
    # committed: it's rebuilt from these files every time (ignored in the
    # repo since 2026-12-01).
    git -C "$HOME/oat-data/stats" add github-traffic-*.csv github-traffic-status.json github-issues*.json github-actions-clones.csv goatcounter-recent.json goatcounter-refs.json kit.json stripe.json bmc.json cws/ vscode/ fallacy/ linkedin/ 2>/dev/null
    if ! git -C "$HOME/oat-data/stats" diff --cached --quiet 2>/dev/null; then
      git -C "$HOME/oat-data/stats" commit -m "Dashboard refresh $(date +%F)" \
        && git -C "$HOME/oat-data/stats" push || true
    else
      echo "no data change; nothing to commit"
    fi
  fi
  unset OAT_PAGEVIEWS OAT_PAGEVIEWS_STATE OAT_PAGEVIEWS_SOURCE
  [ -n "$PV_TMP" ] && rm -f "$PV_TMP"
  [ -n "$ST_TMP" ] && rm -f "$ST_TMP"
  echo "=== done $(date -Is) ==="
} >>"$LOG" 2>&1

[ "${build_rc:-0}" -ne 0 ] && echo "dashboard rebuild FAILED: rc=$build_rc, see $LOG"   # Refresh now shows this

# prune dashboard logs older than 120 days
find "$LOG_DIR" -name 'dashboard-*.log' -mtime +120 -delete 2>/dev/null || true
exit $RC
