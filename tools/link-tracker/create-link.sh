#!/usr/bin/env bash
# create-link.sh — create a new tracked link on oat-link-tracker
# Usage: ./create-link.sh <slug> <destination-url> <campaign-label>
#   Requires ADMIN_TOKEN env var (or LINK_TRACKER_TOKEN), set once via:
#     export LINK_TRACKER_TOKEN="$(wrangler secret list ...)"  # can't retrieve after the fact —
#     if you don't have it saved, generate + set a new one:
#       wrangler secret put ADMIN_TOKEN   (from tools/link-tracker/worker/)
set -euo pipefail

SLUG="${1:?Usage: create-link.sh <slug> <destination-url> <campaign-label>}"
DEST="${2:?Usage: create-link.sh <slug> <destination-url> <campaign-label>}"
CAMPAIGN="${3:?Usage: create-link.sh <slug> <destination-url> <campaign-label>}"

TOKEN="${LINK_TRACKER_TOKEN:-${ADMIN_TOKEN:-}}"
if [[ -z "$TOKEN" ]]; then
  echo "ERROR: Set LINK_TRACKER_TOKEN (or ADMIN_TOKEN) env var first." >&2
  exit 1
fi

# Python writes the JSON, so quotes and backslashes in a value stay part of it.
BODY="$(python3 -c '
import json, sys
print(json.dumps(dict(zip(("slug", "destination_url", "campaign_label"), sys.argv[1:]))))
' "$SLUG" "$DEST" "$CAMPAIGN")"

# The status code comes back on a line of its own after the answer.
if ! REPLY="$(curl -sS -X POST "https://oat-link-tracker.owencorpening.workers.dev/admin/create" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -w '\n%{http_code}' \
  --data-binary @- <<< "$BODY")"; then
  echo "ERROR: Couldn't reach the link tracker. Check whether the link exists before you post it." >&2
  exit 1
fi
STATUS="${REPLY##*$'\n'}"
ANSWER="${REPLY%$'\n'*}"

if [[ "$STATUS" != 200 ]]; then
  echo "ERROR: No link created. The link tracker answered $STATUS: $ANSWER" >&2
  exit 1
fi
python3 -m json.tool <<< "$ANSWER"
