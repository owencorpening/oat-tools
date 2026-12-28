#!/usr/bin/env bash
# Weekly: look for secrets in the whole history of each of my repos in ~/dev, with gitleaks.
# Mine means its origin is on github.com/owencorpening. Any other folder gets a SKIPPED line.
# baselines/<repo>.json lists findings already dealt with; anything else is reported.
#
# Exit status: 0 all clear, 1 a leak was found, 2 at least one repo couldn't be
# checked (and no leak was found in the others). Findings are redacted by gitleaks.
set -uo pipefail
umask 077

REPORT_DIR=~/oat-data/secret-scan
BASELINE_DIR=~/dev/oat-tools/tools/secret-scan/baselines
STAMP=$(date +%Y%m%d)
OWNER=owencorpening
CHECKED=0
LEAKS=()
UNCHECKED=()

notify() { # the exit status and the text above still say it if this can't
  notify-send "$1" "$2" -u critical || echo "(no desktop notification)" >&2
}

couldnt() {
  echo "COULD NOT CHECK: $1" >&2
  UNCHECKED+=("$1")
}

# 0 if gitleaks read the whole history. It exits 0 and says "no leaks found" even
# when git fails partway or the baseline can't be read, so its log decides.
read_everything() {
  ! grep -qE '(^|[[:space:]])(ERR|FTL)([[:space:]]|$)' <<<"$1" && grep -q 'commits scanned' <<<"$1"
}

# 0 if the repo's origin is one of mine. If not, says why it's skipped, or that git couldn't tell.
is_mine() {
  local repo=$1 name origin status
  name=$(basename "$repo")
  origin=$(git --git-dir="$repo/.git" config --local --get remote.origin.url 2>/dev/null)
  status=$?
  if [ "$status" -eq 1 ]; then
    echo "SKIPPED: $name (no origin remote)"
    return 1
  elif [ "$status" -ne 0 ]; then
    couldnt "$name (git can't read its origin, exit $status)"
    return 1
  fi
  grep -qiE "^(https?://([^/@]*@)?|ssh://git@|git@)github\.com[:/]$OWNER/" <<<"$origin" && return 0
  # An address can hold a password or token, so leave out everything before the @.
  echo "SKIPPED: $name (origin is $(sed -E 's#^([a-z+]+://)?.*@#\1#' <<<"$origin"))"
  return 1
}

scan() {
  local repo=$1 name out baseline log status count
  name=$(basename "$repo")
  out="$REPORT_DIR/${name}-${STAMP}.json"
  baseline="$BASELINE_DIR/${name}.json"
  local baseline_flag=()
  [ -e "$baseline" ] && baseline_flag=(--baseline-path "$baseline")

  # An earlier report from today must not stand in for this run's.
  rm -f "$out" || { couldnt "$name (can't replace $out)"; return; }
  log=$(gitleaks detect --source "$repo" --log-opts="--all" "${baseline_flag[@]}" \
    --report-path "$out" --report-format json --exit-code 0 --no-banner --redact 2>&1)
  status=$?
  log=$(sed $'s/\x1b\\[[0-9;]*m//g' <<<"$log") # it is colored even in a pipe

  # The number of findings, or nothing if the report isn't a JSON list.
  count=$(python3 -c 'import json, sys
found = json.load(open(sys.argv[1]))
print(len(found) if isinstance(found, list) else "")' "$out" 2>/dev/null)

  if [ -n "$count" ] && [ "$count" -gt 0 ]; then
    LEAKS+=("$name")
    echo "LEAK FOUND: $name: $count (see $out)"
  fi
  if [ "$status" -ne 0 ]; then
    couldnt "$name (gitleaks failed, exit $status)"
  elif [ -z "$count" ]; then
    couldnt "$name (gitleaks wrote no usable report)"
  elif ! read_everything "$log"; then
    couldnt "$name (gitleaks didn't read all of it: run git fsck there, and check its baseline)"
  else
    CHECKED=$((CHECKED + 1))
    [ "$count" -eq 0 ] && rm -f "$out" # don't accumulate clean-run noise
  fi
}

if ! command -v gitleaks >/dev/null; then
  couldnt "anything (gitleaks isn't installed, or isn't on the PATH)"
elif ! command -v python3 >/dev/null; then
  couldnt "anything (python3 isn't on the PATH)"
elif ! mkdir -p "$REPORT_DIR"; then
  couldnt "anything (can't make $REPORT_DIR)"
else
  for repo in ~/dev/*/; do
    repo=${repo%/}
    if [ -d "$repo/.git" ]; then
      is_mine "$repo" && scan "$repo"
    elif [ -d "$repo" ] && [ ! -e "$repo/.git" ]; then
      echo "SKIPPED: $(basename "$repo") (not a git repo)"
    fi # else a worktree: its history is in the repo it came from
  done
  if [ $((CHECKED + ${#LEAKS[@]} + ${#UNCHECKED[@]})) -eq 0 ]; then
    couldnt "anything (no repos of $OWNER's in ~/dev)"
  fi
fi

if [ "${#LEAKS[@]}" -gt 0 ]; then
  notify "Secret scan: leak found" "Check ~/oat-data/secret-scan/ for details"
fi
if [ "${#UNCHECKED[@]}" -gt 0 ]; then
  notify "Secret scan: could not check ${#UNCHECKED[@]}" "$(printf '%s\n' "${UNCHECKED[@]}" | head -c 300)"
fi
[ "${#LEAKS[@]}" -gt 0 ] && exit 1
[ "${#UNCHECKED[@]}" -gt 0 ] && exit 2
echo "Secret scan: all clear, $CHECKED repo(s) checked."
