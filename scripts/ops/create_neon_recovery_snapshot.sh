#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  printf '::error::%s\n' "$1" >&2
  exit 1
}

: "${NEON_API_KEY:?NEON_API_KEY repository secret is required}"
: "${NEON_PROJECT_ID:?NEON_PROJECT_ID is required}"
: "${NEON_BRANCH_ID:?NEON_BRANCH_ID is required}"
: "${NEON_SNAPSHOT_POLICY_APPROVED:?Owner policy approval is required}"
: "${NEON_SNAPSHOT_RETENTION_SECONDS:?Approved snapshot retention is required}"

[[ "$NEON_SNAPSHOT_POLICY_APPROVED" == "true" ]] || fail "Staging snapshot policy is not owner-approved; set NEON_REL10_SNAPSHOT_POLICY_APPROVED=true only after approving daily frequency and retention."
[[ "$NEON_PROJECT_ID" =~ ^[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon project identifier."
[[ "$NEON_BRANCH_ID" =~ ^[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon branch identifier."
[[ "$NEON_SNAPSHOT_RETENTION_SECONDS" =~ ^[0-9]+$ ]] || fail "Snapshot retention must be an integer number of seconds."
(( NEON_SNAPSHOT_RETENTION_SECONDS >= 3600 && NEON_SNAPSHOT_RETENTION_SECONDS <= 3024000 )) || fail "Snapshot retention must be between 1 hour and 35 days."

command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v jq >/dev/null 2>&1 || fail "jq is required."

run_id="${GITHUB_RUN_ID:-manual}"
attempt="${GITHUB_RUN_ATTEMPT:-1}"
snapshot_name="cirvanna-rel10-${run_id}-${attempt}"
expires_epoch=$(( $(date +%s) + NEON_SNAPSHOT_RETENTION_SECONDS ))
expires_at="$(date -u -d "@${expires_epoch}" '+%Y-%m-%dT%H:%M:%SZ')"
payload="$(jq -cn --arg name "$snapshot_name" --arg expires_at "$expires_at" '{name:$name,expires_at:$expires_at}')"

create_response="$(mktemp)"
list_response="$(mktemp)"
trap 'rm -f "$create_response" "$list_response"' EXIT

base_url="https://console.neon.tech/api/v2"
create_status="$(curl --silent --show-error --connect-timeout 10 --max-time 90 \
  --request POST "${base_url}/projects/${NEON_PROJECT_ID}/branches/${NEON_BRANCH_ID}/snapshot" \
  --header "Authorization: Bearer ${NEON_API_KEY}" \
  --header "Content-Type: application/json" \
  --data "$payload" \
  --output "$create_response" --write-out '%{http_code}')"

[[ "$create_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon snapshot creation failed with HTTP ${create_status}; response body withheld."

snapshot_id="$(jq -r '.snapshot.id // .id // empty' "$create_response")"
[[ "$snapshot_id" =~ ^snap-[a-z0-9-]{1,60}$ ]] || fail "Neon did not return a valid snapshot identifier; response body withheld."

list_status="$(curl --silent --show-error --connect-timeout 10 --max-time 60 \
  --request GET "${base_url}/projects/${NEON_PROJECT_ID}/snapshots" \
  --header "Authorization: Bearer ${NEON_API_KEY}" \
  --header "Accept: application/json" \
  --output "$list_response" --write-out '%{http_code}')"

[[ "$list_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon snapshot inventory verification failed with HTTP ${list_status}; response body withheld."

jq -e --arg id "$snapshot_id" --arg branch "$NEON_BRANCH_ID" \
  '((.snapshots // .) | any(.id == $id and .source_branch_id == $branch))' \
  "$list_response" >/dev/null || fail "Created snapshot was not found for the exact configured source branch."

printf 'Verified staging recovery snapshot: id=%s name=%s expires_at=%s source_branch=%s\n' \
  "$snapshot_id" "$snapshot_name" "$expires_at" "$NEON_BRANCH_ID"
