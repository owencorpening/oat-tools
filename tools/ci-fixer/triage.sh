#!/usr/bin/env bash
# CI fixer, step 1: decide what to do about one failed workflow run, and
# gather the evidence for Claude. No AI here: the regression test is plain git.
#
# Env: REPO (owner/name), RUN_ID, GH_TOKEN, CTX (directory for evidence),
#      GITHUB_OUTPUT (optional; gets mode=..., and the values below).
# Run inside a full-history checkout of REPO.
#
# Modes:
#   skip        not on the watched branch, or a later run already passed
#   infra       no job that ran failed: the failed jobs never got a runner
#               (GitHub capacity, "The job was not acquired by Runner"). Not
#               the code: re-run once, never fix or revert
#   diagnose    not a regression: same code as the last passing run (an
#               outside cause such as an API, a token or a flaky test), no
#               passing run to compare with, only bot commits since, or an
#               answer from GitHub that can't be used
#   fix         commits by a person since the last passing run: fix or revert
#   revert-fix  the fixer's own fix commit failed: revert it and its suspects
set -euo pipefail
: "${REPO:?}" "${RUN_ID:?}" "${CTX:?}"
: "${GH_TOKEN:=$(gh auth token 2>/dev/null || true)}"   # for curl; run locally, gh's own token
mkdir -p "$CTX"
out() { echo "$1=$2"; [ -n "${GITHUB_OUTPUT:-}" ] && echo "$1=$2" >>"$GITHUB_OUTPUT"; return 0; }
note() { printf '%s\n' "$*" >>"$CTX/triage.md"; }
: >"$CTX/triage.md"
# A read that may fail. `gh api` prints GitHub's error message on stdout, the
# same place as an answer, so `$(gh api ... || true)` takes the message for the
# value (oat-content#177). This prints the answer only if the call worked;
# otherwise nothing, with gh's own words in $CTX/read.err.
read_api() {
  local answer
  answer=$(gh api "$@" 2>"$CTX/read.err") || return 1
  printf '%s\n' "$answer"
}
read_error() { head -c 200 "$CTX/read.err" | tr '\n' ' ' | sed 's/ *$//'; }

gh api "repos/$REPO/actions/runs/$RUN_ID" >"$CTX/run.json"
j() { jq -r "$1" "$CTX/run.json"; }
SHA=$(j .head_sha); BRANCH=$(j .head_branch); WF_ID=$(j .workflow_id)
WF_NAME=$(j .name); WF_PATH=$(j .path); RUN_URL=$(j .html_url)
out sha "$SHA"; out branch "$BRANCH"; out workflow_id "$WF_ID"; out run_url "$RUN_URL"
out workflow_name "$WF_NAME"; out workflow_path "$WF_PATH"
note "Failed run: $RUN_URL"
note "Workflow: $WF_NAME ($WF_PATH), branch $BRANCH, commit $SHA"

# Watched branch: the Pages source branch for a Pages build, else the default.
if [[ "$WF_PATH" == dynamic/pages/* ]]; then
  WATCHED=$(read_api "repos/$REPO/pages" -q '.source.branch') ||
    note "Couldn't read the Pages source branch ($(read_error)), so there's no watched branch to compare with."
  out kind pages
else
  WATCHED=$(gh api "repos/$REPO" -q .default_branch)
  out kind workflow
fi
out watched_branch "$WATCHED"
if [ "$BRANCH" != "$WATCHED" ]; then
  note "Skipped: the run is on $BRANCH, not the watched branch $WATCHED."
  out mode skip; exit 0
fi

# A later run of the same workflow on this branch already passed: nothing to
# do. "Later" by run id, which only grows: right after a run completes, the
# API's newest-first list can still show an older run on top (seen
# 2026-11-27), so "the newest run isn't this one" proves nothing.
# (TRIAGE_IGNORE_LATER=1 turns this off, for testing against old runs.)
CREATED=$(j .created_at)
LATER=$(gh api -X GET "repos/$REPO/actions/workflows/$WF_ID/runs" -f branch="$BRANCH" -f status=success \
  -f created=">=$CREATED" -F per_page=20 -q "[.workflow_runs[] | select(.id > $RUN_ID) | .id][0] // \"none\"")
NOW=$(read_api "repos/$REPO/actions/runs/$RUN_ID" -q '.status + " " + (.conclusion // "")' || true)
# No answer isn't "no": then nobody knows whether it has passed since, so it's only diagnosed.
UNSURE=""
if [ -z "$LATER" ] || [ -z "${NOW// /}" ]; then UNSURE="GitHub wouldn't say whether the workflow has passed since"; fi
[ "$LATER" != none ] || LATER=""
# A re-run of this same run (same id, a later attempt) that passed counts too.
if [ -z "$LATER" ] && [ "$NOW" = "completed success" ]; then
  LATER="$RUN_ID, re-run"
fi
if [ -z "${TRIAGE_IGNORE_LATER:-}" ] && [ -n "$LATER" ]; then
  note "Skipped: a later run ($LATER) already passed."
  out mode skip; exit 0
fi

# Jobs that never ran: GitHub couldn't get a runner (seen 2026-12-01 on
# riffkit's macOS job: conclusion "cancelled", runner_id 0, no steps, after
# 15 minutes). If no job that did run failed, the code isn't at fault, and
# with no log there's nothing to judge it by: an empty log once led to a
# revert of good code (riffkit 1448d17).
gh api "repos/$REPO/actions/runs/$RUN_ID/jobs?per_page=100" >"$CTX/jobs.json"
FAILED='.jobs[] | select(.conclusion == "failure" or .conclusion == "timed_out" or .conclusion == "cancelled")'
RAN='((.runner_id // 0) > 0 and (.steps | length) > 0)'
RAN_FAILED=$(jq -r "[$FAILED | select($RAN) | .name] | join(\", \")" "$CTX/jobs.json")
NO_RUNNER=$(jq -r "[$FAILED | select($RAN | not) | .name] | join(\", \")" "$CTX/jobs.json")
out run_attempt "$(j .run_attempt)"
if [ -z "$RAN_FAILED" ] && [ -n "$NO_RUNNER" ]; then
  note "Not the code: the failed job(s) never ran ($NO_RUNNER): GitHub had no runner for them (no steps, no log). Nothing to fix or revert."
  out mode infra; exit 0
fi
[ -n "$RAN_FAILED" ] || UNSURE="GitHub lists no failed job for this run"
[ -n "$NO_RUNNER" ] && note "Never ran (no runner, ignored): $NO_RUNNER"

# Failed-job logs, last 300 lines each (secrets are already masked by GitHub).
: >"$CTX/log.txt"
jq -r "$FAILED | select($RAN) | \"\(.id)\t\(.name)\"" "$CTX/jobs.json" |
while IFS=$'\t' read -r jid jname; do
  { echo "===== job: $jname ($jid), last 300 lines ====="
    # The log can lag the run's completion by a few seconds: retry, and say why
    # if it still can't be read.
    got=0
    for wait in 0 10 20 30; do
      sleep "$wait"
      # curl, not gh api: newer gh refuses to print a body with terminal escape
      # sequences (most Actions logs have colour codes), and older gh doesn't
      # know --allow-escape-sequences. That refusal made every oat-analytics
      # log "unavailable" on 2026-12-06 and 12-07 (oat-tools#76). curl drops
      # the Authorization header on the redirect to the signed log URL.
      if curl -fsSL -H "Authorization: Bearer $GH_TOKEN" \
           -H "Accept: application/vnd.github+json" \
           "https://api.github.com/repos/$REPO/actions/jobs/$jid/logs" \
           >"$CTX/job.log" 2>"$CTX/job.err"; then got=1; break; fi
    done
    # Strip colour codes (and the BOM on the first line) for Claude and the
    # "did it leave a log" check below.
    if [ $got = 1 ]; then tail -n 300 "$CTX/job.log" | sed -E $'s/\x1b\\[[0-9;]*[A-Za-z]//g; s/^\xef\xbb\xbf//'
    else echo "(log unavailable: $(head -c 300 "$CTX/job.err"))"; fi
    rm -f "$CTX/job.log" "$CTX/job.err"
    echo; } >>"$CTX/log.txt"
done
[ -f "$WF_PATH" ] && cp "$WF_PATH" "$CTX/workflow.yml" || true
# Did any failed job leave a log? Without one the fixer must not revert.
if grep -v -e '^===== job: ' -e '^(log unavailable' -e '^$' "$CTX/log.txt" | grep -q .; then
  out logs ok
else
  out logs none
  note "No failed job left a log, so the fixer won't revert anything on this run."
fi

if [ -n "$UNSURE" ]; then
  note "Diagnose only: $UNSURE. Nothing is fixed or reverted."
  out mode diagnose; exit 0
fi

# OSes the fixer only reports on, per repo: the repo's Actions variable
# CI_FIXER_REPORT_ONLY_OS, e.g. "windows,macos" (gh variable set -R OWNER/REPO). For a repo
# that has just started testing on an OS, until its failures there are
# understood. If every failed job that ran is on one of them, diagnose only:
# never fix or revert. A failure on any other OS gets the usual treatment.
# In the workflow it comes from the vars context, where an empty value means
# the repo has no such variable: don't ask the API then, which refuses the
# workflow's token (403). Run locally, it's read from the API: a 404 means no
# such variable, and any other failure is "no list" too, but said out loud.
HELD_RAW=${CI_FIXER_REPORT_ONLY_OS:-}
if [ -z "${CI_FIXER_REPORT_ONLY_OS+set}" ]; then
  if ! HELD_RAW=$(read_api "repos/$REPO/actions/variables/CI_FIXER_REPORT_ONLY_OS" -q .value); then
    HELD_RAW=""
    grep -q 'HTTP 404' "$CTX/read.err" ||
      note "Couldn't read the CI_FIXER_REPORT_ONLY_OS variable ($(read_error)), so no OS is treated as report-only."
  fi
fi
# Only known names count, so a stray word can't match a job by accident.
HOLD_OS="" UNKNOWN_OS=""
for os in $(printf '%s' "$HELD_RAW" | tr 'A-Z' 'a-z' | tr -cs 'a-z0-9' ' '); do
  case "$os" in
    windows|macos|linux|ubuntu) HOLD_OS+="${HOLD_OS:+,}$os" ;;
    *) UNKNOWN_OS+="${UNKNOWN_OS:+, }$os" ;;
  esac
done
[ -z "$UNKNOWN_OS" ] ||
  note "Ignored in the CI_FIXER_REPORT_ONLY_OS variable, not an OS name (windows, macos, linux, ubuntu): ${UNKNOWN_OS:0:200}"
if [ -n "$HOLD_OS" ]; then
  # A job's OS, from its runner labels (windows-latest, macos-14...) or, failing that, its name.
  ON_HELD="((([.labels[]?] + [.name]) | map(ascii_downcase) | join(\" \")) as \$t | (\"$HOLD_OS\" | split(\",\") | any(. as \$o | \$t | test(\$o))))"
  OTHER_FAILED=$(jq -r "[$FAILED | select($RAN) | select($ON_HELD | not) | .name] | join(\", \")" "$CTX/jobs.json")
  if [ -z "$OTHER_FAILED" ]; then
    note "Diagnose only: every failed job ($RAN_FAILED) is on an OS this repo's fixer only reports on ($HOLD_OS, from the CI_FIXER_REPORT_ONLY_OS variable). Nothing is fixed or reverted."
    out mode diagnose; exit 0
  fi
fi

# The fixer's own commits carry a "CI-fixer:" trailer. The author counts too: a
# person's squash merge can quote the trailer, and isn't the fixer's work.
MSG=$(git log -1 --author='^ci-fixer <' --no-walk --format=%B "$SHA" 2>/dev/null || true)
FIXER=$(printf '%s\n' "$MSG" | sed -n 's/^CI-fixer: *//p' | head -1)
if [ "$FIXER" = fix ]; then
  SUSPECTS=$(printf '%s\n' "$MSG" | sed -n 's/^CI-fixer-suspects: *//p' | head -1)
  echo "$SHA $SUSPECTS" | tr ' ' '\n' | grep . >"$CTX/suspects.txt" || true
  note "The failing commit is the fixer's own fix; it and the commits it fixed get reverted."
  out mode revert-fix; exit 0
fi
if [ -n "$FIXER" ]; then
  note "The failing commit is the fixer's own $FIXER commit; it won't act on its own work again. Diagnose only."
  out mode diagnose; exit 0
fi

# Last pass before this run (not after it: a later manual re-run may have passed).
GOOD=$(gh api -X GET "repos/$REPO/actions/workflows/$WF_ID/runs" -f branch="$BRANCH" -f status=success \
  -f created="<$CREATED" -F per_page=1 -q '.workflow_runs[0].head_sha // empty')
out last_good "$GOOD"
if [ -z "$GOOD" ]; then
  note "Not treated as a regression: this workflow has never passed on $BRANCH, so there's nothing to compare with."
  out mode diagnose; exit 0
fi
note "Last passing commit: $GOOD"
if [ "$GOOD" = "$SHA" ]; then
  note "Not a regression: this exact commit passed before. The cause is outside the code (a service, a token, the runner, a flaky test)."
  out mode diagnose; exit 0
fi
if ! git merge-base --is-ancestor "$GOOD" "$SHA" 2>/dev/null; then
  note "Not treated as a regression: the last passing commit isn't an ancestor of this one (history was rewritten)."
  out mode diagnose; exit 0
fi

# Suspects: commits since the last pass, minus bots and the fixer.
git log --reverse --format='%H%x09%an%x09%s' "$GOOD..$SHA" >"$CTX/range.tsv"
awk -F'\t' '$2 !~ /\[bot\]$/ && $2 != "ci-fixer"' "$CTX/range.tsv" | cut -f1 >"$CTX/suspects.txt"
if [ ! -s "$CTX/suspects.txt" ]; then
  note "Not treated as a regression: only bot commits since the last pass."
  out mode diagnose; exit 0
fi
note "Suspect commits (since the last pass, oldest first):"
while read -r s; do note "- $(git log -1 --format='%h %an: %s' "$s")"; done <"$CTX/suspects.txt"
while read -r s; do git show --stat --patch --format='commit %H%nAuthor: %an%nDate: %ad%n%n%B' "$s"; done <"$CTX/suspects.txt" \
  | head -c 300000 >"$CTX/suspects.patch" || true   # git's complaint when head stops reading isn't a failure
out mode fix
