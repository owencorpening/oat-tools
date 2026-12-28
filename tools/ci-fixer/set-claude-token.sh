#!/usr/bin/env bash
# Store a Claude Code OAuth token as the CLAUDE_CODE_OAUTH_TOKEN secret in
# every owencorpening repo that runs a workflow file or a GitHub Pages build
# (or the repos named on the command line). The fix-failed-build workflow uses it.
#
#   1. claude setup-token          (browser sign-in; copy the token it prints)
#   2. tools/ci-fixer/set-claude-token.sh [repo ...]
#
# The token is read from a hidden prompt and piped to `gh secret set` on
# stdin: it never appears on screen, in shell history or in process arguments.
# It's also kept in the system keyring (secret-tool: service ci-fixer, account
# claude-oauth-token), so later runs reuse it without asking. --new asks again
# and replaces the kept one.
# Rerun it when you add a repo with a workflow, or when the token is replaced.
# A repo that fails is reported, the others still get the secret, and the script
# exits 1.
set +ax # "bash -x" would print the token, and exporting would hand it to every command
unset token
set -euo pipefail
OWNER=owencorpening
KEYRING=(service ci-fixer account claude-oauth-token)
NEW=0; repos=(); failed=()
for arg in "$@"; do
  if [ "$arg" = --new ]; then NEW=1
  elif [[ "$arg" == *sk-ant-* ]]; then
    echo "That looks like a token. Don't put it on the command line, where the shell's history keeps it: run this without it and paste it when asked. Nothing stored. Replace that token if others use this computer." >&2; exit 2
  elif [[ "$arg" =~ ^\.?[A-Za-z0-9_][A-Za-z0-9._-]*$ ]]; then repos+=("$arg")
  else echo "usage: $0 [--new] [repo ...] (repo names without $OWNER/)" >&2; exit 2; fi
done

if [ ${#repos[@]} -eq 0 ]; then
  echo "Finding repos with workflows (about a minute)..."
  all=$(gh repo list "$OWNER" --limit 200 --json name,isFork,isArchived \
    -q '.[] | select((.isFork or .isArchived) | not) | .name') || { echo "Couldn't list the repos. Nothing stored." >&2; exit 1; }
  for r in $all; do
    # Workflow files and GitHub Pages builds count; Dependabot's
    # dependency-graph job doesn't (nothing committed can break it).
    printf '.' >&2
    if n=$(gh api "repos/$OWNER/$r/actions/workflows" \
          -q '[.workflows[] | select(.path | startswith("dynamic/dependabot") | not)] | length' 2>/dev/null) && [[ "$n" =~ ^[0-9]+$ ]]; then
      [ "$n" -eq 0 ] || repos+=("$r")
    else
      failed+=("$r")
    fi
  done
  echo >&2
  [ ${#failed[@]} -eq 0 ] || echo "Couldn't see whether these have workflows, so they're left out: ${failed[*]}" >&2
fi
[ ${#repos[@]} -gt 0 ] || { echo "No repos with workflows found." >&2; exit 1; }
echo "Repos: ${repos[*]}"

token=""
if [ $NEW = 0 ] && command -v secret-tool >/dev/null; then
  token=$(secret-tool lookup "${KEYRING[@]}" 2>/dev/null || true)
  [ -n "$token" ] && echo "Using the token kept in the keyring (--new to replace it)."
fi
from_prompt=0
if [ -z "$token" ]; then
  read -rsp "Paste the token from 'claude setup-token' (hidden), then Enter: " token || true; echo
  from_prompt=1
fi
token="${token//[[:space:]]/}"
[ -n "$token" ] || { echo "No token entered." >&2; exit 1; }
# Show only the type prefix and the length, never the token itself.
if [[ "$token" == sk-ant-oat* ]]; then
  echo "Got an OAuth token (sk-ant-oat..., ${#token} characters)."
else
  echo "That doesn't look like a 'claude setup-token' token (expected sk-ant-oat...). Nothing stored." >&2
  exit 1
fi

if [ $from_prompt = 1 ] && command -v secret-tool >/dev/null; then
  printf '%s' "$token" | secret-tool store --label="CI fixer: Claude Code OAuth token" "${KEYRING[@]}" \
    && echo "Kept it in the keyring for next time." || echo "Couldn't keep it in the keyring, so the next run asks again." >&2
fi

for r in "${repos[@]}"; do
  if printf '%s' "$token" | gh secret set CLAUDE_CODE_OAUTH_TOKEN -R "$OWNER/$r" >/dev/null; then
    echo "  set in $r"
  else
    echo "  NOT set in $r" >&2; failed+=("$r")
  fi
done
unset token
[ ${#failed[@]} -eq 0 ] || { echo "Not done: ${failed[*]}. Rerun with those names." >&2; exit 1; }
echo "Done. Check with: gh secret list -R $OWNER/<repo>"
