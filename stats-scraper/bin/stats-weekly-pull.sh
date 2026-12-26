#!/usr/bin/env bash
# Weekly Substack stats pull, run unattended by a systemd user timer
# (~/.config/systemd/user/stats-weekly-pull.{service,timer}, ExecStart points here).
#
# LinkedIn is NOT pulled here any more (2026-12-07): LinkedIn's User Agreement
# bans scraping and automated access, so its dashboard numbers now come from
# analytics exports Owen downloads by hand (linkedin_exports.py, picked up
# hourly). The prompt below tells Claude to skip LinkedIn, and the
# playwright-stats browser profile is only used for Substack.
#
# Launches Claude Code headless against the stats-scraper prompt. The guard
# (pull_guard.py: 3 days on lastRun in config.local.json) makes this a safe
# no-op only after an unforced pull on Friday or Saturday; forced manual pulls
# don't move its clock, so they never skip this run.
#
# Scheduled: Sunday 03:00 America/Chicago (systemd user timer stats-weekly-pull.timer).
# Logs (outside the ~/oat-data/stats git repo, so they're never committed):
#   ~/.local/state/stats-scraper/logs/
set -uo pipefail

# cron has a minimal environment: load node (nvm) and ~/.local/bin onto PATH
export NVM_DIR="$HOME/.nvm"
# shellcheck disable=SC1091
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null 2>&1
export PATH="$HOME/.local/bin:$PATH"

LOG_DIR="$HOME/.local/state/stats-scraper/logs"
mkdir -p "$LOG_DIR"

# One weekly pull at a time. Not the lock the other jobs share: this can take
# half an hour, and the hourly job would give up waiting. The rebuild at the
# end takes the shared one itself.
exec 8>"$HOME/.local/state/stats-scraper/weekly-pull.lock"
flock -n 8 || { echo "another weekly pull is running; leaving it to that one" >&2; exit 1; }

LOG="$LOG_DIR/pull-$(date +%Y-%m-%d_%H%M%S).log"

PROMPT='Read /home/owen/dev/oat-tools/stats-scraper/prompt-template.md in full and carry out the instructions in its "Prompt" section exactly, including reading config.local.json first for substackSubdomain, outputPath, and postsPerPull. Pull Substack only: do not open, fetch or read any linkedin.com page. Follow the "Substack dates omit the year" section. This requires the playwright-stats MCP server; if it is not available, stop and report rather than scraping another way. Do every step including step 5 (update lastRun) and step 6 (commit and push the ~/oat-data/stats repo).'

{
  echo "=== stats weekly pull $(date -Is) ==="
  # Isolated browser profile; headless has no approver, so skip permission prompts.
  cd "$HOME/dev/oat-tools/stats-scraper" && timeout 1800 claude -p "$PROMPT" --dangerously-skip-permissions 8>&-   # a browser left open mustn't keep the lock
} >>"$LOG" 2>&1
rc=$?
echo "=== exit rc=$rc $(date -Is) ===" >>"$LOG"

# Chrome Web Store stats for Search Grid: official API (no browser, no
# scraping), same guard via cws.lastRun in config.local.json. Its own
# failure line, so the dashboard flags the right panel. Credentials come from
# the keyring; this needs the session's keyring unlocked, as `gh` does.
{
  echo "=== cws pull $(date -Is) ==="
  python3 -I "$HOME/dev/oat-tools/stats-scraper/cws_stats.py"
} >>"$LOG" 2>&1
cws_rc=$?
echo "=== cws exit rc=$cws_rc $(date -Is) ===" >>"$LOG"
if [ $cws_rc -ne 0 ]; then
  echo "[$(date -Is)] cws pull FAILED rc=$cws_rc — $LOG" >>"$LOG_DIR/failures.log"
  command -v notify-send >/dev/null 2>&1 && notify-send -u critical "Chrome Web Store stats pull failed" "rc=$cws_rc — see $LOG" 2>/dev/null || true
fi

# Rebuild the dashboard from the fresh data. Shared with the nightly dashboard
# timer — it logs separately and only commits when the data actually changed.
"$(dirname "$(readlink -f "$0")")/stats-refresh-dashboard.sh"
dash_rc=$?   # it logs its own failure

if [ $rc -ne 0 ]; then
  echo "[$(date -Is)] stats pull FAILED rc=$rc — $LOG" >>"$LOG_DIR/failures.log"
  # best-effort desktop notification (works only if a session bus is reachable)
  command -v notify-send >/dev/null 2>&1 && notify-send -u critical "Weekly stats pull failed" "rc=$rc — see $LOG" 2>/dev/null || true
fi

# prune logs older than 120 days
find "$LOG_DIR" -name 'pull-*.log' -mtime +120 -delete 2>/dev/null || true
# The first step that failed gives the exit code.
for code in $rc $cws_rc $dash_rc; do [ "$code" -ne 0 ] && exit "$code"; done
exit 0
