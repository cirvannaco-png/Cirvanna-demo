#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'CURL'
#!/usr/bin/env bash
set -Eeuo pipefail
method="GET"
url=""
output=""
data=""
while (($#)); do
  case "$1" in
    --request) method="$2"; shift 2 ;;
    --output) output="$2"; shift 2 ;;
    --data) data="$2"; shift 2 ;;
    --write-out) shift 2 ;;
    --header|--connect-timeout|--max-time) shift 2 ;;
    --silent|--show-error|--url) shift ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
printf '%s %s\n' "$method" "$url" >> "$CURL_MARKER"
if [[ "$method" == "GET" && "$url" == */branches ]]; then
  if [[ "${PITR_EXISTING:-false}" == "true" ]]; then
    jq -cn --arg name "$PITR_BRANCH_NAME" --arg timestamp "$PITR_EXPECTED_TIMESTAMP" \
      '{branches:[{id:"br-main",name:"main"},{id:"br-test-pitr",name:$name,parent_timestamp:$timestamp}]} ' > "$output"
  else
    jq -cn --argjson count "${PITR_BRANCH_COUNT:-6}" \
      '{branches:[range(0;$count)|{id:("br-existing-"+tostring),name:("existing-"+tostring)}]} ' > "$output"
  fi
  printf '200'
elif [[ "$method" == "POST" ]]; then
  if [[ "$url" == */restore ]]; then
    printf '%s' "$data" > "$PITR_RESTORE_PAYLOAD_FILE"
    printf '{"branch":{"id":"br-test-pitr"}}' > "$output"
    printf '200'
  else
    printf '%s' "$data" > "$PITR_PAYLOAD_FILE"
    jq -cn --arg name "$PITR_BRANCH_NAME" '{branch:{id:"br-test-pitr",name:$name}}' > "$output"
    printf '201'
  fi
elif [[ "$method" == "GET" && "$url" == */branches/* ]]; then
  jq -cn --arg name "$PITR_BRANCH_NAME" --arg timestamp "${PITR_ACTUAL_TIMESTAMP:-$PITR_EXPECTED_TIMESTAMP}" --arg created "$PITR_CREATED_AT" \
    '{branch:{id:"br-test-pitr",name:$name,current_state:"ready",parent_id:"br-main",parent_timestamp:$timestamp,parent_lsn:"0/5A3F348",created_at:$created}}' > "$output"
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

now="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
target="$(date -u -d '5 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
old="$(date -u -d '7 hours ago' '+%Y-%m-%dT%H:%M:%SZ')"
branch_name="cirvanna-rel10-pitr-123"
common_env=(
  "PATH=$tmp/bin:$PATH"
  "CURL_MARKER=$tmp/curl-called"
  "PITR_PAYLOAD_FILE=$tmp/payload.json"
  "PITR_RESTORE_PAYLOAD_FILE=$tmp/restore-payload.json"
  "PITR_BRANCH_NAME=$branch_name"
  "PITR_EXPECTED_TIMESTAMP=$target"
  "PITR_CREATED_AT=$now"
  "NEON_API_KEY=unit-test-only"
  "NEON_PROJECT_ID=twilight-leaf-50209271"
  "NEON_BRANCH_ID=br-main"
  "GITHUB_RUN_ID=123"
  "REL10_PITR_TIMESTAMP=$target"
  "NEON_PITR_POLICY_APPROVED=true"
)

# Missing owner policy and an explicitly unapproved policy must fail before provider traffic.
# A missing owner policy must fail before provider traffic.
if env "PATH=$tmp/bin:$PATH" "CURL_MARKER=$tmp/missing-policy-called" \
  "NEON_API_KEY=unit-test-only" "NEON_PROJECT_ID=twilight-leaf-50209271" \
  "NEON_BRANCH_ID=br-main" "GITHUB_RUN_ID=123" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/missing-policy.log" 2>&1; then
  echo "Expected missing PITR policy to fail closed" >&2; exit 1
fi
grep -q "Owner-approved staging PITR policy is required" "$tmp/missing-policy.log"
[[ ! -e "$tmp/missing-policy-called" ]] || { echo "Provider traffic occurred without policy configuration" >&2; exit 1; }

if env "${common_env[@]}" NEON_PITR_POLICY_APPROVED=false \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/unapproved.log" 2>&1; then
  echo "Expected unapproved PITR policy to fail closed" >&2; exit 1
fi
grep -q "not owner-approved" "$tmp/unapproved.log"
[[ ! -e "$tmp/curl-called" ]] || { echo "Provider traffic occurred before policy approval" >&2; exit 1; }

# Approval is deliberately exact and case-sensitive; ambiguous values fail closed.
if env "${common_env[@]}" NEON_PITR_POLICY_APPROVED=TRUE \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/ambiguous-policy.log" 2>&1; then
  echo "Expected ambiguous PITR policy value to fail closed" >&2; exit 1
fi
grep -q "not owner-approved" "$tmp/ambiguous-policy.log"
[[ ! -e "$tmp/curl-called" ]] || { echo "Provider traffic occurred for ambiguous policy" >&2; exit 1; }

# Missing credentials must fail before any provider traffic.
if env "PATH=$tmp/bin:$PATH" "CURL_MARKER=$tmp/missing-secret-called" \
  "NEON_PROJECT_ID=twilight-leaf-50209271" "NEON_BRANCH_ID=br-main" "GITHUB_RUN_ID=123" \
  "NEON_PITR_POLICY_APPROVED=true" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/missing.log" 2>&1; then
  echo "Expected missing API key to fail closed" >&2; exit 1
fi
[[ ! -e "$tmp/missing-secret-called" ]] || { echo "Provider traffic occurred without API key" >&2; exit 1; }

# A historical PITR branch is created with no endpoint and verified at ready state.
env "${common_env[@]}" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/create.log"
grep -q "id=br-test-pitr" "$tmp/create.log"
grep -q "compute_endpoint=none" "$tmp/create.log"
jq -e --arg timestamp "$target" '.branch.parent_id == "br-main" and .branch.parent_timestamp == $timestamp and (has("endpoints") | not)' "$tmp/payload.json" >/dev/null
[[ "$(grep -c '^POST .*\/branches

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST .*\/branches

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_ACTUAL_TIMESTAMP="$target" REL10_PITR_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# Missing and malformed timestamps fail before provider traffic.
: > "$tmp/missing-timestamp-called"
if env "${common_env[@]}" -u REL10_PITR_TIMESTAMP CURL_MARKER="$tmp/missing-timestamp-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/missing-timestamp.log" 2>&1; then
  echo "Expected missing restore timestamp to fail closed" >&2; exit 1
fi
[[ ! -s "$tmp/missing-timestamp-called" ]] || { echo "Provider traffic occurred without a restore timestamp" >&2; exit 1; }
: > "$tmp/malformed-timestamp-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="2026-12-22T03:38:03+00:00" CURL_MARKER="$tmp/malformed-timestamp-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/malformed-timestamp.log" 2>&1; then
  echo "Expected non-canonical timestamp to fail closed" >&2; exit 1
fi
grep -q "exact UTC format" "$tmp/malformed-timestamp.log"
[[ ! -s "$tmp/malformed-timestamp-called" ]] || { echo "Provider traffic occurred with a malformed timestamp" >&2; exit 1; }

# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses the documented restore endpoint and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^POST .*\/restore

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^GET ' "$tmp/curl-called")" == "2" ]]
jq -e --arg parent "br-main" '.branch.parent_id == $parent and (has("parent_timestamp") | not)' "$tmp/payload.json" >/dev/null
jq -e --arg source "br-main" --arg timestamp "$target" '.source_branch_id == $source and .source_timestamp == $timestamp' "$tmp/restore-payload.json" >/dev/null

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called" || true)" == "0" ]]
[[ "$(grep -c '^POST .*\/restore

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^POST .*\/restore

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^GET ' "$tmp/curl-called")" == "2" ]]
jq -e --arg parent "br-main" '.branch.parent_id == $parent and (has("parent_timestamp") | not)' "$tmp/payload.json" >/dev/null
jq -e --arg source "br-main" --arg timestamp "$target" '.source_branch_id == $source and .source_timestamp == $timestamp' "$tmp/restore-payload.json" >/dev/null

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called" || true)" == "1" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^POST .*\/restore

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
 "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^GET ' "$tmp/curl-called")" == "2" ]]
jq -e --arg parent "br-main" '.branch.parent_id == $parent and (has("parent_timestamp") | not)' "$tmp/payload.json" >/dev/null
jq -e --arg source "br-main" --arg timestamp "$target" '.source_branch_id == $source and .source_timestamp == $timestamp' "$tmp/restore-payload.json" >/dev/null

# A retry reuses the same run-scoped branch and does not issue another POST.
: > "$tmp/curl-called"
env "${common_env[@]}" PITR_EXISTING=true bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# Reusing an existing run-scoped branch must still match the requested PITR point.
# A stale branch within the retention window is not an acceptable idempotent replay.
stale="$(date -u -d '30 seconds ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/reuse-mismatch-called"
if env "${common_env[@]}" PITR_EXISTING=true PITR_EXPECTED_TIMESTAMP="$stale" \
  CURL_MARKER="$tmp/reuse-mismatch-called" \
  bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST ' "$tmp/reuse-mismatch-called" || true)" == "0" ]]
# The Free plan's ten-branch cap is enforced before creation.
: > "$tmp/curl-called"
if env "${common_env[@]}" PITR_BRANCH_COUNT=10 bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]

# A timestamp outside the six-hour history window is rejected before provider traffic.
: > "$tmp/curl-called"
if env "${common_env[@]}" REL10_PITR_TIMESTAMP="$old" bash "$root/scripts/ops/create_neon_pitr_recovery_branch.sh" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]] || { echo "Provider traffic occurred for stale PITR timestamp" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: missing API credentials fail closed before provider traffic"
echo "PASS: historical branch uses parent_timestamp and creates no compute endpoint"
echo "PASS: ready branch is verified against the exact source and six-hour history window"
echo "PASS: retries reuse the same run-scoped branch"
echo "PASS: Free-plan branch quota is enforced before creation"
echo "PASS: timestamps outside the Free history window fail closed"
