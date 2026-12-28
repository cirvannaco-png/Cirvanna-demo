#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  printf '::error::%s\n' "$1" >&2
  exit 1
}

: "${NEON_PITR_POLICY_APPROVED:?Owner-approved staging PITR policy is required}"
[[ "$NEON_PITR_POLICY_APPROVED" == "true" ]] || fail "Staging PITR recovery is not owner-approved; set NEON_REL10_PITR_POLICY_APPROVED=true only after confirming the staging target, zero-cost limits, and recovery drill window."

: "${NEON_API_KEY:?NEON_API_KEY repository secret is required}"
: "${NEON_PROJECT_ID:?NEON_PROJECT_ID is required}"
: "${NEON_BRANCH_ID:?NEON_BRANCH_ID is required}"
: "${GITHUB_RUN_ID:?GITHUB_RUN_ID is required}"
: "${REL10_PITR_TIMESTAMP:?Exact UTC recovery target is required}"

[[ "$NEON_PROJECT_ID" =~ ^[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon project identifier."
[[ "$NEON_BRANCH_ID" =~ ^br-[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon source branch identifier."
[[ "$NEON_TARGET_BRANCH_ID" =~ ^br-[a-z0-9-]{1,60}$ ]] || fail "Invalid Neon target branch identifier."
[[ -n "$NEON_TARGET_BRANCH_NAME" ]] || fail "Neon target branch name is required."
[[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ ]] || fail "Invalid GitHub workflow run identifier."

for command_name in curl jq date sleep seq; do
  command -v "$command_name" >/dev/null 2>&1 || fail "$command_name is required."
done

api="https://console.neon.tech/api/v2"
branch_name="$NEON_TARGET_BRANCH_NAME"
target_timestamp="$REL10_PITR_TIMESTAMP"
[[ "$target_timestamp" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || fail "PITR timestamp must use exact UTC format YYYY-MM-DDTHH:MM:SSZ."
target_epoch="$(date -u -d "$target_timestamp" '+%s' 2>/dev/null)" || fail "PITR timestamp is not a valid UTC date."
now_epoch="$(date -u '+%s')"
(( target_epoch <= now_epoch - 60 )) || fail "PITR timestamp must be at least 60 seconds in the past."
(( target_epoch >= now_epoch - 21600 )) || fail "PITR timestamp is outside the Neon Free six-hour history window."

list_response="$(mktemp)"
endpoint_response="$(mktemp)"
restore_response="$(mktemp)"
operation_response="$(mktemp)"
branch_response="$(mktemp)"
final_list_response="$(mktemp)"
final_endpoint_response="$(mktemp)"
trap 'rm -f "$list_response" "$endpoint_response" "$restore_response" "$operation_response" "$branch_response" "$final_list_response" "$final_endpoint_response"' EXIT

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

branch_count_before="$(jq '.branches | length' "$list_response")"
(( branch_count_before < 10 )) || fail "Neon Free branch limit is full; restore would require an automatic backup branch."
backup_prefix="${branch_name}_old_"
existing_backup_count="$(jq -r --arg prefix "$backup_prefix" '[.branches[] | select(.name | startswith($prefix))] | length' "$list_response")"
[[ "$existing_backup_count" == "0" ]] || fail "An automatic pre-restore backup already exists for this target; refusing to repeat PITR before operator reconciliation."
source_exists="$(jq -r --arg id "$NEON_BRANCH_ID" '[.branches[] | select(.id == $id and (.parent_id == null or .parent_id == ""))] | length' "$list_response")"
[[ "$source_exists" == "1" ]] || fail "Configured PITR source is missing or is not a root branch."
target_matches="$(jq -r --arg id "$NEON_TARGET_BRANCH_ID" --arg name "$branch_name" --arg parent "$NEON_BRANCH_ID" '[.branches[] | select(.id == $id and .name == $name and .parent_id == $parent)] | length' "$list_response")"
[[ "$target_matches" == "1" ]] || fail "Pre-created isolated recovery target does not match the configured ID, name, and source parent."
target_children="$(jq -r --arg id "$NEON_TARGET_BRANCH_ID" '[.branches[] | select(.parent_id == $id)] | length' "$list_response")"
[[ "$target_children" == "0" ]] || fail "Recovery target has child branches; refusing restore."
branch_id="$NEON_TARGET_BRANCH_ID"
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

# Confirm the target is unprotected and has no compute before an overwrite restore.
[[ "$(jq -r '.branch.protected // false' "$branch_response")" == "false" ]] || fail "Neon recovery target is protected; refusing restore."
endpoint_status="$(request GET "$api/projects/$NEON_PROJECT_ID/endpoints" "$endpoint_response")"
[[ "$endpoint_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon endpoint inventory failed with HTTP $endpoint_status; response body withheld."
jq -e '.endpoints | type == "array"' "$endpoint_response" >/dev/null || fail "Neon endpoint inventory response was malformed."
target_endpoint_count="$(jq -r --arg id "$branch_id" '[.endpoints[] | select(.branch_id == $id)] | length' "$endpoint_response")"
[[ "$target_endpoint_count" == "0" ]] || fail "Recovery target has a compute endpoint; refusing a potentially billable restore."

# Verify target identity and parent before restore.
pre_restore_name="$(jq -r '.branch.name // empty' "$branch_response")"
pre_restore_parent="$(jq -r '.branch.parent_id // empty' "$branch_response")"
[[ "$pre_restore_name" == "$branch_name" ]] || fail "Existing recovery target name does not match the configured branch."
[[ "$pre_restore_parent" == "$NEON_BRANCH_ID" ]] || fail "Existing PITR branch parent does not match the configured staging source."

# Use Neon's documented branch-restore endpoint for timestamp-to-WAL mapping.
# Branch creation alone is not treated as proof of a historical restore point.
restore_payload="$(jq -cn --arg source "$NEON_BRANCH_ID" --arg timestamp "$target_timestamp" \
  '{source_branch_id:$source,source_timestamp:$timestamp}')"
restore_status="$(request POST "$api/projects/$NEON_PROJECT_ID/branches/$branch_id/restore" "$restore_response" "$restore_payload")"
[[ "$restore_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon historical restore failed with HTTP $restore_status; response body withheld."
jq -e '.operations | type == "array" and length >= 1' "$restore_response" >/dev/null || fail "Neon restore response did not include an operation to track."
restore_operation_id="$(jq -r '.operations[0].id // empty' "$restore_response")"
[[ "$restore_operation_id" =~ ^[0-9a-fA-F-]{36}$ ]] || fail "Neon restore response did not include a valid operation identifier."

# Neon control-plane operations are asynchronous; wait for the restore operation itself.
operation_finished=false
for attempt in $(seq 1 12); do
  operation_http="$(request GET "$api/projects/$NEON_PROJECT_ID/operations/$restore_operation_id" "$operation_response")"
  [[ "$operation_http" =~ ^2[0-9][0-9]$ ]] || fail "Neon restore operation lookup failed with HTTP $operation_http; response body withheld."
  operation_state="$(jq -r '.operation.status // .status // empty' "$operation_response")"
  case "$operation_state" in
    finished) operation_finished=true; break ;;
    failed|cancelled|skipped) fail "Neon restore operation ended in terminal state: $operation_state." ;;
    scheduling|running|cancelling) sleep 5 ;;
    *) fail "Neon restore operation returned an unknown status." ;;
  esac
done
[[ "$operation_finished" == "true" ]] || fail "Neon restore operation did not finish within 60 seconds."

restored=false
for attempt in $(seq 1 12); do
  status="$(request GET "$api/projects/$NEON_PROJECT_ID/branches/$branch_id" "$branch_response")"
  [[ "$status" =~ ^2[0-9][0-9]$ ]] || fail "PITR branch post-restore verification failed with HTTP $status; response body withheld."
  jq -e '.branch | type == "object"' "$branch_response" >/dev/null || fail "Neon post-restore branch response was malformed."
  current_state="$(jq -r '.branch.current_state // empty' "$branch_response")"
  if [[ "$current_state" == "ready" ]]; then
    restored=true
    break
  fi
  if [[ "$current_state" == "failed" || "$current_state" == "deleted" ]]; then
    fail "Neon PITR branch entered terminal state after restore: $current_state."
  fi
  sleep 5
done
[[ "$restored" == "true" ]] || fail "PITR branch did not return to ready state after historical restore."

actual_parent="$(jq -r '.branch.parent_id // empty' "$branch_response")"
actual_timestamp="$(jq -r '.branch.parent_timestamp // empty' "$branch_response")"
parent_lsn="$(jq -r '.branch.parent_lsn // empty' "$branch_response")"
[[ "$actual_parent" == "$NEON_BRANCH_ID" ]] || fail "PITR branch parent does not match the configured staging source."
[[ -n "$actual_timestamp" && -n "$parent_lsn" ]] || fail "Neon did not return the PITR parent timestamp and LSN."
[[ "$parent_lsn" =~ ^[0-9A-Fa-f]{1,8}/[0-9A-Fa-f]{1,8}$ ]] || fail "Neon returned an invalid PITR parent LSN."

[[ "$actual_timestamp" == "$target_timestamp" ]] || fail "Neon restored parent timestamp does not exactly match the requested PITR timestamp."

final_list_status="$(request GET "$api/projects/$NEON_PROJECT_ID/branches" "$final_list_response")"
[[ "$final_list_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon post-restore branch inventory failed with HTTP $final_list_status; response body withheld."
branch_count_after="$(jq '.branches | length' "$final_list_response")"
(( branch_count_after == branch_count_before + 1 )) || fail "Neon restore did not create exactly one automatic backup branch; branch inventory changed unexpectedly."
backup_prefix="${branch_name}_old_"
backup_count="$(jq -r --arg prefix "$backup_prefix" '[.branches[] | select(.name | startswith($prefix))] | length' "$final_list_response")"
[[ "$backup_count" == "1" ]] || fail "Neon automatic pre-restore backup branch was not found exactly once."
backup_branch_name="$(jq -r --arg prefix "$backup_prefix" '.branches[] | select(.name | startswith($prefix)) | .name' "$final_list_response")"
backup_branch_id="$(jq -r --arg prefix "$backup_prefix" '.branches[] | select(.name | startswith($prefix)) | .id' "$final_list_response")"
[[ "$backup_branch_id" =~ ^br-[a-z0-9-]{1,60}$ ]] || fail "Neon automatic backup branch identifier was invalid."

final_endpoint_status="$(request GET "$api/projects/$NEON_PROJECT_ID/endpoints" "$final_endpoint_response")"
[[ "$final_endpoint_status" =~ ^2[0-9][0-9]$ ]] || fail "Neon post-restore endpoint inventory failed with HTTP $final_endpoint_status; response body withheld."
jq -e '.endpoints | type == "array"' "$final_endpoint_response" >/dev/null || fail "Neon post-restore endpoint inventory was malformed."
target_endpoint_count="$(jq -r --arg id "$branch_id" '[.endpoints[] | select(.branch_id == $id)] | length' "$final_endpoint_response")"
[[ "$target_endpoint_count" == "0" ]] || fail "Neon recovery target unexpectedly has a compute endpoint after restore."
backup_endpoint_count="$(jq -r --arg id "$backup_branch_id" '[.endpoints[] | select(.branch_id == $id)] | length' "$final_endpoint_response")"
[[ "$backup_endpoint_count" == "0" ]] || fail "Neon automatic backup branch unexpectedly has a compute endpoint."


printf 'Verified Neon historical PITR restore: run_id=%s target_id=%s target_name=%s source=%s requested_timestamp=%s actual_timestamp=%s parent_lsn=%s operation_id=%s backup_id=%s backup_name=%s branch_count_before=%s branch_count_after=%s compute_endpoint=none\n' \
  "$GITHUB_RUN_ID" "$branch_id" "$branch_name" "$actual_parent" "$target_timestamp" "$actual_timestamp" "$parent_lsn" "$restore_operation_id" "$backup_branch_id" "$backup_branch_name" "$branch_count_before" "$branch_count_after"
