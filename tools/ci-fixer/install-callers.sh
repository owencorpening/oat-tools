#!/usr/bin/env bash
# Write .github/workflows/fix-failed-build.yml into each repo (committed
# straight to its default branch through the GitHub API), watching every
# workflow the repo runs except Dependabot's and the fixer itself.
#
#   tools/ci-fixer/install-callers.sh [--dry-run] repo [repo ...]
#
# Rerun it after adding or renaming a workflow in a repo: it rewrites the file
# with the current workflow names, and does nothing if they haven't changed.
# The repo also needs the CLAUDE_CODE_OAUTH_TOKEN secret (set-claude-token.sh).
# A repo that fails is reported, the others still get theirs, and the script
# exits 1.
set -euo pipefail
OWNER=owencorpening
usage() { echo "usage: $0 [--dry-run] repo [repo ...]" >&2; exit 2; }
# --dry-run counts wherever it stands, and anything odd stops the script before
# it writes: "repo --dry-run" used to write to the repo.
DRY=0; repos=()
for arg in "$@"; do
  if [ "$arg" = --dry-run ]; then DRY=1
  elif [[ "$arg" =~ ^\.?[A-Za-z0-9_][A-Za-z0-9._-]*$ ]]; then repos+=("$arg")
  else echo "Not a repo name (without $OWNER/) or an option: $arg" >&2; usage; fi
done
[ ${#repos[@]} -gt 0 ] || usage
FILE=.github/workflows/fix-failed-build.yml
# The reusable fixer lives at a different path (ci-fixer.yml), so writing
# oat-tools' own caller can't overwrite it (it did once, 2026-11-27). And a file
# at $FILE without this line, which every caller has, isn't replaced.
MARK="Written by tools/ci-fixer/install-callers.sh"
# oat-web is skipped: oat-content's publish job replaces its whole contents,
# so a caller there is wiped on the next publish; its build comes from
# oat-content, which has its own caller.
SKIP_REPOS=" oat-web "
# Not watched: oat-content's "Check live site" (check-live-site.yml). It fails
# when the live site is wrong or GitHub Pages is slow, which no commit to
# oat-content caused, so the fixer must never revert anything for it.

install_caller() {
  local repo=$1 found names list content branch old="" sha="" resp text args commit
  # Names to watch, as JSON strings, which are also valid YAML whatever is in
  # them. gh prints an error's body on stdout, so test its exit status: the body
  # isn't a list of names, and no names isn't the same as no answer.
  found=$(gh api --paginate "repos/$OWNER/$repo/actions/workflows?per_page=100" -q '.workflows[]
      | select(.path | startswith("dynamic/dependabot") | not)
      | select(.path != ".github/workflows/fix-failed-build.yml" and .path != ".github/workflows/ci-fixer.yml")
      | select(.name != "CI fixer")
      | select(.path != ".github/workflows/check-live-site.yml")
      | .name | @json') || { echo "$repo: couldn't list its workflows, nothing written" >&2; return 1; }
  [ -n "$found" ] || { echo "$repo: no workflows to watch, skipped"; return 0; }
  mapfile -t names < <(printf '%s\n' "$found" | sort -u)
  # GitHub's Pages workflow is listed as "pages-build-deployment" but its runs
  # are named "pages build and deployment"; watch both.
  case $'\n'"$found"$'\n' in *$'\n"pages-build-deployment"\n'*) names+=('"pages build and deployment"') ;; esac
  list=$(printf '%s, ' "${names[@]}"); list="[${list%, }]"

  content=$(cat <<EOF
# CI fixer: when a workflow below fails, check whether a commit broke it. If
# so, fix it (or revert the commit) straight on the branch and open an issue;
# if not, open an issue with a diagnosis. The logic lives in
# owencorpening/oat-tools (.github/workflows/ci-fixer.yml and
# tools/ci-fixer/). Written by tools/ci-fixer/install-callers.sh; rerun that
# after adding or renaming a workflow here.
name: Fix failed build

on:
  workflow_run:
    workflows: $list
    types: [completed]

permissions:
  contents: write   # push the fix or the revert
  issues: write     # report what it did
  actions: write    # read the failed logs; re-run the workflow
  pages: write      # request a Pages build after a fix

jobs:
  fix:
    if: github.event.workflow_run.conclusion == 'failure'
    uses: owencorpening/oat-tools/.github/workflows/ci-fixer.yml@main
    with:
      run_id: \${{ github.event.workflow_run.id }}
      head_branch: \${{ github.event.workflow_run.head_branch }}
    secrets:
      CLAUDE_CODE_OAUTH_TOKEN: \${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
EOF
)
  if [ $DRY = 1 ]; then echo "== $repo"; echo "$content"; return 0; fi

  branch=$(gh api "repos/$OWNER/$repo" -q .default_branch) \
    || { echo "$repo: couldn't read its default branch, nothing written" >&2; return 1; }
  if resp=$(gh api "repos/$OWNER/$repo/contents/$FILE?ref=$branch" -q '.sha + " " + .content' 2>/dev/null); then
    old=$resp
  elif ! [[ "$resp" =~ \"status\":\ *\"404\" ]]; then # only a 404 means there is no file yet
    echo "$repo: couldn't read $FILE, nothing written" >&2; return 1
  fi
  if [ -n "$old" ]; then
    sha=${old%% *}
    text=$(printf '%s' "${old#* }" | tr -d '\n' | base64 -d) || { echo "$repo: couldn't decode $FILE, nothing written" >&2; return 1; }
    [ "$text" != "$content" ] || { echo "$repo: up to date"; return 0; }
    case "$text" in *"$MARK"*) ;; *) echo "$repo: $FILE wasn't written by this script, left alone. Move it, then rerun." >&2; return 1 ;; esac
  fi
  args=(-X PUT "repos/$OWNER/$repo/contents/$FILE" -f branch="$branch"
        -f message="Add the CI fixer (fix-failed-build.yml)"$'\n\n'"Watches: $list"
        -f content="$(printf '%s\n' "$content" | base64 -w0)")
  [ -n "$old" ] && args+=(-f sha="$sha")
  commit=$(gh api "${args[@]}" -q '.commit.sha[0:7]') || { echo "$repo: GitHub refused the commit" >&2; return 1; }
  echo "$repo: committed $commit to $branch"
}

failed=()
for repo in "${repos[@]}"; do
  case "$SKIP_REPOS" in *" ${repo,,} "*) echo "$repo: skipped (see SKIP_REPOS)"; continue ;; esac # GitHub ignores case
  install_caller "$repo" || failed+=("$repo")
done
[ ${#failed[@]} -eq 0 ] || { echo "Not done: ${failed[*]}" >&2; exit 1; }
