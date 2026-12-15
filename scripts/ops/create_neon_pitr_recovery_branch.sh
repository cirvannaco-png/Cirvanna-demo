#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  printf '::error::%s\\n' "$1" >&2
  exit 1
}

: "${NEON_PITR_POLICY_APPROVED:?Owner-approved staging PITR policy is required}"
[[ "$NEON_PITR_POLICY_APPROVED" == "true" ]] || fail "Staging PITR recovery is not owner-approved; set NEON_REL10_PITR_POLICY_APPROVED=true only after confirming the staging target, zero-cost limits, and recovery drill window."

: "${NEON_API_KEY:?NEON_API_KEY repository secret is required}"
: "${NEON_PROJECT_ID:?NEON_PROJECT_ID is required}"
: "${NEON_BRANCH_ID:?NEON_BRANCH_ID is required}"
: "${GITHUB_RUN_ID:?GITHUB_RUN_ID is required}"

[[ "$NEON_PROJECT_ID" =~ ^[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon project identifier."
[[ "$NEON_BRANCH_ID" =~ ^[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon source branch identifier."
[[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ ]] || fail "Invalid GitHub workflow run identifier."

for command_name in curl jq date sleep seq head; do
  command -v "$command_name" >/dev/null 2>&1 || fail "$command_name is required."
fi

api="https://console.neon.tech/api/v2"
branch_name="cirvanna-rel10-pitr-${GITHUB_RUN_ID}"
target_timestamp="${REL10_PITR_TIMESTAMP:-$(date -u -d '5 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')}"
target_epoch="$(date -u -d "$target_timestamp" '+%s' 2>/dev/null)" || fail "PITR timestamp is not a valid UTC date."
now_epoch="$(date -u '+%s')"
(( target_epoch <= now_epoch - 60 )) || fail "PITR timestamp must be at least 60 seconds in the past."
(( target_epoch >= now_epoch - 21600 )) || fail "PITR timestamp is outside the Neon Free six-hour history window."

list_response="$(mktemp)"
create_response="$(mktemp)"
branch_response="$(mktemp)"
trap 'rm -f "$list_response" "$create_response" "$branch_response"' EXIT

request() {
  local method="$1" url="$2" output="$3" data="${4:-}"
  local -a args=(--silent --show-error --connect-timeout 10 --max-time 45
    --request "$method" "$url"
    --header "Authorization: Bearer $NEON_API_KEY"
    --header "Accept: application/json"
    --output "$output" --write-out '%{http_code}')
  if [[ -n "$data" ]]; then
    args+=(--header "Content-Type: application/json" --data "$data")
  fi
  curl "${args[@]}"
}

list_status="$(request GET "$api/projects/$NEON_PROJECT_ID/branches" "$list_response")"
[[ "$list_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon branch inventory failed with HTTP $list_status; response body withheld."
jq -e '.branches | type == "array"' "$list_response" >/dev/null || fail "Neon branch inventory response was malformed."

existing_id="$(jq -r --arg name "$branch_name" '.branches[] | select(.name == $name) | .id' "$list_response" | head -n 1)"
if [[ -n "$existing_id" ]]; then
  branch_id="$existing_id"
  printf 'Reusing existing PITR drill branch for this workflow run.\\n'
else
  branch_count="$(jq '.branches | length' "$list_response")"
  (( branch_count < 10 )) || fail "Neon Free branch limit reached; no recovery branch was created."
  payload="$(jq -cn --arg parent "$NEON_BRANCH_ID" --arg name "$branch_name" --arg timestamp "$target_timestamp" \\
    '{branch:{parent_id:$parent,name:$name,parent_timestamp:$timestamp}}')"
  # Deliberately omit endpoints: this PITR branch is created without a compute endpoint.
  create_status="$(request POST "$api/projects/$NEON_PROJECT_ID/branches" "$create_response" "$payload")"
  [[ "$create_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon PITR branch creation failed with HTTP $create_status; response body withheld."
  branch_id="$(jq -r '.branch.id // empty' "$create_response")"
  [[ "$branch_id" =~ ^br-[a-z0-9-]{1,60}$ ]] || fail "Neon did not return a valid PITR branch identifier; response body withheld."
fi

[[ "$branch_id" =~ ^br-[a-z0-9-]{1,60}$ ]] || fail "Invalid PITR branch identifier."

ready=false
for attempt in $(seq 1 12); do
  status="$(request GET "$api/projects/$NEON_PROJECT_ID/branches/$branch_id" "$branch_response")"
  [[ "$status" =~ ^2[0-9][0-9]$ ]] || fail "PITR branch verification failed with HTTP $status; response body withheld."
  jq -e '.branch | type == "object"' "$branch_response" >/dev/null || fail "PITR branch detail response was malformed."
  current_state="$(jq -r '.branch.current_state // empty' "$branch_response")"
  if [[ "$current_state" == "ready" ]]; then
    ready=true
    break
  fi
  if [[ "$current_state" == "failed" || "$current_state" == "deleted" ]]; then
    fail "Neon PITR branch entered terminal state: $current_state."
  fi
  sleep 5
done
[[ "$ready" == "true" ]] || fail "PITR branch did not reach ready state within 60 seconds."

actual_parent="$(jq -r '.branch.parent_id // empty' "$branch_response")"
actual_timestamp="$(jq -r '.branch.parent_timestamp // empty' "$branch_response")"
created_at="$(jq -r '.branch.created_at // empty' "$branch_response")"
parent_lsn="$(jq -r '.branch.parent_lsn // empty' "$branch_response")"
[[ "$actual_parent" == "$NEON_BRANCH_ID" ]] || fail "PITR branch parent does not match the configured staging source."
[[ -n "$actual_timestamp" && -n "$created_at" ]] || fail "Neon did not return the PITR parent timestamp and creation time."

parent_epoch="$(date -u -d "$actual_timestamp" '+%s' 2>/dev/null)" || fail "Neon returned an invalid PITR parent timestamp."
created_epoch="$(date -u -d "$created_at" '+%s' 2>/dev/null)" || fail "Neon returned an invalid branch creation time."
delta=$((created_epoch - parent_epoch))
(( delta >= 0 && delta <= 21600 )) || fail "PITR parent timestamp was not within the six-hour history window at branch creation."

if [[ -n "${REL10_PITR_TIMESTAMP:-}" && "$existing_id" == "" ]]; then
  expected_delta=$((parent_epoch - target_epoch))
  (( expected_delta < 0 )) && expected_delta=$((-expected_delta))
  (( expected_delta <= 60 )) || fail "Neon branch parent timestamp differs from the requested PITR timestamp by more than 60 seconds."
fi

printf 'Verified Neon historical PITR branch: id=%s name=%s parent=%s parent_timestamp=%s parent_lsn=%s created_at=%s compute_endpoint=none\\n' \\
  "$branch_id" "$branch_name" "$actual_parent" "$actual_timestamp" "$parent_lsn" "$created_at"
