#!/usr/bin/env bash
set -euo pipefail

# Weekly check: for every Apps Script project (any directory under the scan
# root with a .clasp.json), clasp-pull the live version into a scratch copy
# and diff it against the files in that directory. It compares the files as
# they are on disk, committed or not.
#
# Pull-and-flag only — never writes into the real project directory, never
# pushes, never commits. A found difference is reported and the whole run
# exits non-zero, so OnFailure=notify-failure@%n.service fires; reconciling
# drift (like ghost-tracker's manual reconcile-and-diff-report flow) stays
# a deliberate, reviewed action, not something this script does for you.
#
# Usage: check.sh [scan-root]   (default: ~/dev)
#
# Exit status: 0 all clear, 1 drift found, 2 at least one project couldn't be
# checked (and no drift was found in the others).

SCAN_ROOT="${1:-$HOME/dev}"
REPORT_DIR=~/oat-data/apps-script-drift-check
umask 077
mkdir -p "$REPORT_DIR"
STAMP=$(date +%Y%m%d)

for tool in clasp python3; do
  if ! command -v "$tool" >/dev/null; then
    echo "Apps Script drift check: COULD NOT CHECK: $tool isn't installed, or isn't on the PATH." >&2
    exit 2
  fi
done

SCRATCH_ROOT=$(mktemp -d)
trap 'rm -rf "$SCRATCH_ROOT"' EXIT

CHECKED=0
DRIFTED=()
UNCHECKED=()

# The live copy goes into the scratch folder whatever rootDir says, so that a
# pull can't write anywhere else. Prints rootDir, relative to the project.
scratch_config='import json, sys
config = json.load(open(sys.argv[1], encoding="utf-8"))
root = config.get("rootDir") or "."
if "rootDir" in config:
    config["rootDir"] = ""
json.dump(config, open(sys.argv[2], "w", encoding="utf-8"))
print(root)'

if ! find "$SCAN_ROOT" -not -path '*/node_modules/*' -iname '.clasp.json' -print0 > "$SCRATCH_ROOT/projects"; then
  UNCHECKED+=("some folders under $SCAN_ROOT (can't be read)")
fi

while IFS= read -r -d '' clasp_json; do
  project_dir=$(dirname "$clasp_json")
  # Skip anything under node_modules or a prior scratch/temp copy of itself
  case "$project_dir" in */node_modules/*) continue ;; esac

  CHECKED=$((CHECKED + 1))
  rel="${project_dir#"$HOME"/}"
  label=$(echo "$rel" | tr '/' '_')
  scratch="$SCRATCH_ROOT/$label"
  mkdir -p "$scratch"
  if ! root_dir=$(python3 -c "$scratch_config" "$clasp_json" "$scratch/.clasp.json" 2>/dev/null); then
    UNCHECKED+=("$rel (its .clasp.json can't be read)")
    continue
  fi
  source_dir="$project_dir/$root_dir"

  # </dev/null: clasp must not read the list of projects this loop is reading,
  # and must not wait for an answer nobody will type.
  if ! said=$(cd "$scratch" && timeout "${CLASP_TIMEOUT:-120}" clasp pull 2>&1 </dev/null); then
    if grep -qiE 'invalid_grant|invalid_rapt|credentials|log ?in|unauthenticated' <<<"$said"; then
      UNCHECKED+=("$rel (clasp's sign-in has expired: run clasp login)")
    else
      UNCHECKED+=("$rel (clasp pull failed: no network, or no access to the project)")
    fi
    continue
  fi
  # Every Apps Script project has this file, so without it nothing really came.
  if [ ! -s "$scratch/appsscript.json" ]; then
    UNCHECKED+=("$rel (clasp pull brought no project)")
    continue
  fi

  # Compare only the files clasp actually pulled (the live project's real
  # file set) against their same-named counterpart in git, if any. The
  # project directory can and does hold unrelated files alongside the
  # Apps Script source (companion client JS, a Python bridge script,
  # __pycache__, etc.) — those aren't part of the live project and must
  # not be reported as "drift" just for not existing on the live side.
  out="$REPORT_DIR/${label}-${STAMP}.diff"
  : > "$out"
  file_drifted=0
  while IFS= read -r -d '' live_file; do
    fname="${live_file#"$scratch"/}"
    [ "$fname" = ".clasp.json" ] && continue
    # clasp pull always writes script files with a .js extension, even
    # when the git copy is tracked as .gs (a valid, interchangeable
    # scriptExtensions entry per .clasp.json — Ghost Tracker uses .js,
    # image-capture still uses .gs). Try those before concluding "not
    # tracked", and only for scripts: Page.html is not Page.gs.
    candidates=("$source_dir/$fname")
    case "$fname" in *.js) candidates+=("$source_dir/${fname%.js}.gs" "$source_dir/${fname%.js}.ts") ;; esac
    git_file=""
    for candidate in "${candidates[@]}"; do
      [ -f "$candidate" ] && { git_file="$candidate"; break; }
    done
    if [ -z "$git_file" ]; then
      echo "=== $rel/$fname: exists live, not here ===" >> "$out"
      file_drifted=1
    elif ! diff -u "$git_file" "$live_file" >> "$out" 2>&1; then
      file_drifted=1
    fi
  done < <(find "$scratch" -type f -print0)

  if [ "$file_drifted" -eq 1 ]; then
    DRIFTED+=("$rel")
    echo "DRIFT: $rel (see $out)"
  else
    rm -f "$out"   # clean run — don't accumulate noise
  fi
done < "$SCRATCH_ROOT/projects"

if [ "$CHECKED" -eq 0 ] && [ "${#UNCHECKED[@]}" -eq 0 ]; then
  UNCHECKED+=("anything (no .clasp.json found under $SCAN_ROOT)")
fi

if [ "${#UNCHECKED[@]}" -gt 0 ]; then
  echo "Apps Script drift check: COULD NOT CHECK:" >&2
  printf '  - %s\n' "${UNCHECKED[@]}" >&2
fi
if [ "${#DRIFTED[@]}" -gt 0 ]; then
  echo "Apps Script drift found in ${#DRIFTED[@]} of $CHECKED project(s):"
  printf '  - %s\n' "${DRIFTED[@]}"
  echo "See $REPORT_DIR/ for diffs. Reconcile manually — this check never auto-applies changes."
  exit 1
fi
[ "${#UNCHECKED[@]}" -gt 0 ] && exit 2

echo "Apps Script drift check: all clear, $CHECKED project(s) checked."
