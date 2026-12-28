#!/usr/bin/env bash
set -Eeuo pipefail
trap 'rc=$?; printf "FAIL: test line %s (exit %s)\n" "$LINENO" "$rc" >&2' ERR

root="$(cd "$(dirname "$0")/../.." && pwd)"
script="$root/scripts/ops/create_neon_pitr_recovery_branch.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'CURL'
#!/usr/bin/env bash
set -Eeuo pipefail
method=GET
url=""
output=""
data=""
while (($#)); do
  case "$1" in
    --request) method="$2"; shift 2 ;;
    --output) output="$2"; shift 2 ;;
    --data) data="$2"; shift 2 ;;
    --write-out|--header|--connect-timeout|--max-time) shift 2 ;;
    --silent|--show-error) shift ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
printf '%s %s\n' "$method" "$url" >> "$CURL_MARKER"
if [[ "$method" == "GET" && "$url" == */branches ]]; then
  extras=7
  if [[ "$PITR_MODE" == "branch-limit" ]]; then extras=8; fi
  if [[ "$PITR_MODE" == "existing-backup" && ! -f "$PITR_RESTORE_PAYLOAD_FILE" ]]; then extras=6; fi
  if [[ -f "$PITR_RESTORE_PAYLOAD_FILE" && "$PITR_MODE" != "backup-missing" ]]; then
    jq -cn --arg target "$PITR_TARGET_BRANCH_ID" --arg name "$PITR_TARGET_BRANCH_NAME" --argjson extras "$extras" \
      '{branches:[{id:"br-main",name:"main"},{id:$target,name:$name,parent_id:"br-main"},{id:"br-backup",name:($name+"_old_2026-12-20T03:17:53Z"),parent_id:"br-main"}] + [range(0;$extras)|{id:("br-extra-"+tostring),name:("extra-"+tostring),parent_id:"br-main"}]}' > "$output"
  elif [[ "$PITR_MODE" == "existing-backup" && ! -f "$PITR_RESTORE_PAYLOAD_FILE" ]]; then
    jq -cn --arg target "$PITR_TARGET_BRANCH_ID" --arg name "$PITR_TARGET_BRANCH_NAME" --arg parent "$PITR_ACTUAL_PARENT" --argjson extras "$extras" \
      '{branches:[{id:"br-main",name:"main"},{id:$target,name:$name,parent_id:$parent},{id:"br-backup-existing",name:($name+"_old_previous"),parent_id:"br-main"}] + [range(0;$extras)|{id:("br-extra-"+tostring),name:("extra-"+tostring),parent_id:"br-main"}]}' > "$output"
  else
    jq -cn --arg target "$PITR_TARGET_BRANCH_ID" --arg name "$PITR_TARGET_BRANCH_NAME" --argjson extras "$extras" \
      --arg parent "$PITR_ACTUAL_PARENT" \
      '{branches:[{id:"br-main",name:"main"},{id:$target,name:$name,parent_id:$parent}] + [range(0;$extras)|{id:("br-extra-"+tostring),name:("extra-"+tostring),parent_id:"br-main"}]}' > "$output"
  fi
  printf '200'
elif [[ "$method" == "GET" && "$url" == */endpoints ]]; then
  if [[ "$PITR_MODE" == "target-compute" ]]; then
    jq -cn --arg id "$PITR_TARGET_BRANCH_ID" '{endpoints:[{id:"ep-target",branch_id:$id,current_state:"idle"}]}' > "$output"
  else
    printf '{"endpoints":[]}' > "$output"
  fi
  printf '200'
elif [[ "$method" == "GET" && "$url" == */operations/* ]]; then
  jq -cn --arg status "$PITR_OPERATION_STATUS" \
    '{operation:{id:"123e4567-e89b-12d3-a456-426614174000",status:$status}}' > "$output"
  printf '200'
elif [[ "$method" == "GET" && "$url" == */branches/* ]]; then
  jq -cn --arg id "$PITR_TARGET_BRANCH_ID" --arg name "$PITR_TARGET_BRANCH_NAME" \
    --arg parent "$PITR_ACTUAL_PARENT" --arg timestamp "$PITR_ACTUAL_TIMESTAMP" \
    '{branch:{id:$id,name:$name,current_state:"ready",parent_id:$parent,protected:false,parent_timestamp:$timestamp,parent_lsn:"0/5A3F348"}}' > "$output"
  printf '200'
elif [[ "$method" == "POST" && "$url" == */restore ]]; then
  printf '%s' "$data" > "$PITR_RESTORE_PAYLOAD_FILE"
  printf '{"operations":[{"id":"123e4567-e89b-12d3-a456-426614174000","action":"restore_branch","status":"running"}]}' > "$output"
  printf '200'
else
  echo "Unexpected mock curl request: $method $url" >&2
  exit 1
fi
CURL
chmod +x "$tmp/bin/curl"
cat > "$tmp/bin/sleep" <<'SLEEP'
#!/usr/bin/env bash
exit 0
SLEEP
chmod +x "$tmp/bin/sleep"

target="$(date -u -d '5 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
old="$(date -u -d '7 hours ago' '+%Y-%m-%dT%H:%M:%SZ')"
target_id="br-raspy-butterfly-bh586ohg"
target_name="cirvanna-rel10-exact-pitr-check-2026-12-22-0338z"

run_base() {
  rm -f "$tmp/restore-payload.json"
  env \
    "PATH=$tmp/bin:$PATH" \
    "CURL_MARKER=$tmp/curl-called" \
    "PITR_RESTORE_PAYLOAD_FILE=$tmp/restore-payload.json" \
    "PITR_TARGET_BRANCH_ID=$target_id" \
    "PITR_TARGET_BRANCH_NAME=$target_name" \
    "PITR_ACTUAL_PARENT=br-main" \
    "PITR_ACTUAL_TIMESTAMP=$target" \
    "PITR_OPERATION_STATUS=finished" \
    "PITR_MODE=normal" \
    "NEON_API_KEY=unit-test-only" \
    "NEON_PROJECT_ID=twilight-leaf-50209271" \
    "NEON_BRANCH_ID=br-main" \
    "NEON_TARGET_BRANCH_ID=$target_id" \
    "NEON_TARGET_BRANCH_NAME=$target_name" \
    "GITHUB_RUN_ID=123" \
    "REL10_PITR_TIMESTAMP=$target" \
    "$@" \
    bash "$script"
}

# Missing owner policy must fail before provider traffic.
: > "$tmp/missing-policy-called"
if env "PATH=$tmp/bin:$PATH" "CURL_MARKER=$tmp/missing-policy-called" \
  "NEON_API_KEY=unit-test-only" "NEON_PROJECT_ID=twilight-leaf-50209271" \
  "NEON_BRANCH_ID=br-main" "NEON_TARGET_BRANCH_ID=$target_id" \
  "NEON_TARGET_BRANCH_NAME=$target_name" "GITHUB_RUN_ID=123" "REL10_PITR_TIMESTAMP=$target" \
  bash "$script" >"$tmp/missing-policy.log" 2>&1; then
  echo "Expected missing PITR policy to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/missing-policy-called" ]]

# False and ambiguous policy values fail before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=false >"$tmp/unapproved.log" 2>&1; then
  echo "Expected unapproved PITR policy to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]
if run_base NEON_PITR_POLICY_APPROVED=TRUE >"$tmp/ambiguous.log" 2>&1; then
  echo "Expected ambiguous PITR policy to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

# Missing credentials and timestamps fail before provider traffic.
if run_base NEON_PITR_POLICY_APPROVED=true NEON_API_KEY= >"$tmp/missing-key.log" 2>&1; then
  echo "Expected missing API key to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP= >"$tmp/missing-timestamp.log" 2>&1; then
  echo "Expected missing timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="2026-12-22T03:38:03+00:00" >"$tmp/malformed-timestamp.log" 2>&1; then
  echo "Expected non-canonical timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

# Reuse the existing no-compute branch; restore creates exactly one backup branch.
run_base NEON_PITR_POLICY_APPROVED=true >"$tmp/restore.log"
grep -q "backup_id=br-backup" "$tmp/restore.log"
jq -e --arg source "br-main" --arg timestamp "$target" \
  '.source_branch_id == $source and .source_timestamp == $timestamp' "$tmp/restore-payload.json" >/dev/null
[[ "$(grep -c '^POST .*\/branches\/br-raspy-butterfly-bh586ohg\/restore$' "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^POST .*\/branches$' "$tmp/curl-called" || true)" == "0" ]]
[[ "$(grep -c '^GET .*\/operations\/' "$tmp/curl-called")" == "1" ]]
grep -q "branch_count_before=9 branch_count_after=10 compute_endpoint=none" "$tmp/restore.log"

# An existing automatic backup means this target has already been restored; retries must stop before another overwrite.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=existing-backup >"$tmp/existing-backup.log" 2>&1; then
  echo "Expected existing automatic backup to prevent a repeat restore" >&2; exit 1
fi
grep -q "automatic pre-restore backup already exists" "$tmp/existing-backup.log"
[[ "$(grep -c '^POST .*restore
if run_base NEON_PITR_POLICY_APPROVED=true PITR_ACTUAL_PARENT=br-wrong >"$tmp/wrong-parent.log" 2>&1; then
  echo "Expected wrong-parent target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=target-compute >"$tmp/target-compute.log" 2>&1; then
  echo "Expected compute-attached target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=branch-limit >"$tmp/branch-limit.log" 2>&1; then
  echo "Expected full branch quota to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]

# Failed or skipped restore operations must not be treated as success.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=failed >"$tmp/operation-failed.log" 2>&1; then
  echo "Expected failed Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: failed" "$tmp/operation-failed.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=skipped >"$tmp/operation-skipped.log" 2>&1; then
  echo "Expected skipped Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: skipped" "$tmp/operation-skipped.log"

# A mismatched timestamp or missing automatic backup must fail closed.
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$stale" >"$tmp/mismatch.log" 2>&1; then
  echo "Expected provider timestamp mismatch to fail closed" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/mismatch.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=backup-missing >"$tmp/backup-missing.log" 2>&1; then
  echo "Expected missing automatic backup branch to fail closed" >&2; exit 1
fi
grep -q "branch inventory changed unexpectedly" "$tmp/backup-missing.log"

# The six-hour history window is enforced before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy, credentials and exact UTC timestamp fail closed"
echo "PASS: pre-existing no-compute target identity, parent and child state are verified"
echo "PASS: compute-attached targets and full branch quota fail before restore"
echo "PASS: documented Neon restore endpoint receives exact source and timestamp"
echo "PASS: asynchronous restore operation must finish successfully"
echo "PASS: exact timestamp and valid LSN are verified after restore"
echo "PASS: exactly one automatic backup branch is preserved without compute"
echo "PASS: no extra target branch is created; branch count increases by exactly one"
 "$tmp/curl-called" || true)" == "0" ]]

# A wrong parent, attached compute, or full branch quota fails before restore.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_ACTUAL_PARENT=br-wrong >"$tmp/wrong-parent.log" 2>&1; then
  echo "Expected wrong-parent target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=target-compute >"$tmp/target-compute.log" 2>&1; then
  echo "Expected compute-attached target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=branch-limit >"$tmp/branch-limit.log" 2>&1; then
  echo "Expected full branch quota to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]

# Failed or skipped restore operations must not be treated as success.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=failed >"$tmp/operation-failed.log" 2>&1; then
  echo "Expected failed Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: failed" "$tmp/operation-failed.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=skipped >"$tmp/operation-skipped.log" 2>&1; then
  echo "Expected skipped Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: skipped" "$tmp/operation-skipped.log"

# A mismatched timestamp or missing automatic backup must fail closed.
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$stale" >"$tmp/mismatch.log" 2>&1; then
  echo "Expected provider timestamp mismatch to fail closed" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/mismatch.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=backup-missing >"$tmp/backup-missing.log" 2>&1; then
  echo "Expected missing automatic backup branch to fail closed" >&2; exit 1
fi
grep -q "branch inventory changed unexpectedly" "$tmp/backup-missing.log"

# The six-hour history window is enforced before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy, credentials and exact UTC timestamp fail closed"
echo "PASS: pre-existing no-compute target identity, parent and child state are verified"
echo "PASS: compute-attached targets and full branch quota fail before restore"
echo "PASS: documented Neon restore endpoint receives exact source and timestamp"
echo "PASS: asynchronous restore operation must finish successfully"
echo "PASS: exact timestamp and valid LSN are verified after restore"
echo "PASS: exactly one automatic backup branch is preserved without compute"
echo "PASS: no extra target branch is created; branch count increases by exactly one"
 "$tmp/curl-called" || true)" == "0" ]]

if run_base NEON_PITR_POLICY_APPROVED=true PITR_ACTUAL_PARENT=br-wrong >"$tmp/wrong-parent.log" 2>&1; then
  echo "Expected wrong-parent target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=target-compute >"$tmp/target-compute.log" 2>&1; then
  echo "Expected compute-attached target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=branch-limit >"$tmp/branch-limit.log" 2>&1; then
  echo "Expected full branch quota to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]

# Failed or skipped restore operations must not be treated as success.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=failed >"$tmp/operation-failed.log" 2>&1; then
  echo "Expected failed Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: failed" "$tmp/operation-failed.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=skipped >"$tmp/operation-skipped.log" 2>&1; then
  echo "Expected skipped Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: skipped" "$tmp/operation-skipped.log"

# A mismatched timestamp or missing automatic backup must fail closed.
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$stale" >"$tmp/mismatch.log" 2>&1; then
  echo "Expected provider timestamp mismatch to fail closed" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/mismatch.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=backup-missing >"$tmp/backup-missing.log" 2>&1; then
  echo "Expected missing automatic backup branch to fail closed" >&2; exit 1
fi
grep -q "branch inventory changed unexpectedly" "$tmp/backup-missing.log"

# The six-hour history window is enforced before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy, credentials and exact UTC timestamp fail closed"
echo "PASS: pre-existing no-compute target identity, parent and child state are verified"
echo "PASS: compute-attached targets and full branch quota fail before restore"
echo "PASS: documented Neon restore endpoint receives exact source and timestamp"
echo "PASS: asynchronous restore operation must finish successfully"
echo "PASS: exact timestamp and valid LSN are verified after restore"
echo "PASS: exactly one automatic backup branch is preserved without compute"
echo "PASS: no extra target branch is created; branch count increases by exactly one"
 "$tmp/curl-called" || true)" == "0" ]]

# A wrong parent, attached compute, or full branch quota fails before restore.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_ACTUAL_PARENT=br-wrong >"$tmp/wrong-parent.log" 2>&1; then
  echo "Expected wrong-parent target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=target-compute >"$tmp/target-compute.log" 2>&1; then
  echo "Expected compute-attached target to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=branch-limit >"$tmp/branch-limit.log" 2>&1; then
  echo "Expected full branch quota to fail closed" >&2; exit 1
fi
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "0" ]]

# Failed or skipped restore operations must not be treated as success.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=failed >"$tmp/operation-failed.log" 2>&1; then
  echo "Expected failed Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: failed" "$tmp/operation-failed.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_OPERATION_STATUS=skipped >"$tmp/operation-skipped.log" 2>&1; then
  echo "Expected skipped Neon restore operation to fail closed" >&2; exit 1
fi
grep -q "terminal state: skipped" "$tmp/operation-skipped.log"

# A mismatched timestamp or missing automatic backup must fail closed.
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$stale" >"$tmp/mismatch.log" 2>&1; then
  echo "Expected provider timestamp mismatch to fail closed" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/mismatch.log"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=backup-missing >"$tmp/backup-missing.log" 2>&1; then
  echo "Expected missing automatic backup branch to fail closed" >&2; exit 1
fi
grep -q "branch inventory changed unexpectedly" "$tmp/backup-missing.log"

# The six-hour history window is enforced before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy, credentials and exact UTC timestamp fail closed"
echo "PASS: pre-existing no-compute target identity, parent and child state are verified"
echo "PASS: compute-attached targets and full branch quota fail before restore"
echo "PASS: documented Neon restore endpoint receives exact source and timestamp"
echo "PASS: asynchronous restore operation must finish successfully"
echo "PASS: exact timestamp and valid LSN are verified after restore"
echo "PASS: exactly one automatic backup branch is preserved without compute"
echo "PASS: no extra target branch is created; branch count increases by exactly one"
