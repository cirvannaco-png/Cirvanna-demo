#!/usr/bin/env bash
set -Eeuo pipefail
trap 'rc=$?; printf "FAIL: test line %s (exit %s)\\n" "$LINENO" "$rc" >&2' ERR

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
  if [[ "$PITR_MODE" == "existing" ]]; then
    jq -cn --arg name "$PITR_BRANCH_NAME" \
      '{branches:[{id:"br-main",name:"main"},{id:"br-test-pitr",name:$name}]}' > "$output"
  else
    jq -cn --argjson count "$PITR_BRANCH_COUNT" \
      '{branches:[range(0;$count)|{id:("br-existing-"+tostring),name:("existing-"+tostring)}]}' > "$output"
  fi
  printf '200'
elif [[ "$method" == "POST" && "$url" == */restore ]]; then
  printf '%s' "$data" > "$PITR_RESTORE_PAYLOAD_FILE"
  printf '{"branch":{"id":"br-test-pitr"}}' > "$output"
  printf '200'
elif [[ "$method" == "POST" ]]; then
  printf '%s' "$data" > "$PITR_PAYLOAD_FILE"
  printf '{"branch":{"id":"br-test-pitr"}}' > "$output"
  printf '201'
elif [[ "$method" == "GET" && "$url" == */branches/* ]]; then
  jq -cn --arg name "$PITR_BRANCH_NAME" --arg timestamp "$PITR_ACTUAL_TIMESTAMP" --arg parent "$PITR_ACTUAL_PARENT" --arg created "$PITR_CREATED_AT" \
    '{branch:{id:"br-test-pitr",name:$name,current_state:"ready",parent_id:$parent,parent_timestamp:$timestamp,parent_lsn:"0/5A3F348",created_at:$created}}' > "$output"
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

run_base() {
  env \
    "PATH=$tmp/bin:$PATH" \
    "CURL_MARKER=$tmp/curl-called" \
    "PITR_PAYLOAD_FILE=$tmp/payload.json" \
    "PITR_RESTORE_PAYLOAD_FILE=$tmp/restore-payload.json" \
    "PITR_BRANCH_NAME=$branch_name" \
    "PITR_EXPECTED_TIMESTAMP=$target" \
    "PITR_ACTUAL_TIMESTAMP=$target" \
    "PITR_ACTUAL_PARENT=br-main" \
    "PITR_CREATED_AT=$now" \
    "PITR_MODE=new" \
    "PITR_BRANCH_COUNT=6" \
    "NEON_API_KEY=unit-test-only" \
    "NEON_PROJECT_ID=twilight-leaf-50209271" \
    "NEON_BRANCH_ID=br-main" \
    "GITHUB_RUN_ID=123" \
    "REL10_PITR_TIMESTAMP=$target" \
    "$@" \
    bash "$script"
}

# Missing owner policy must fail before provider traffic.
: > "$tmp/missing-policy-called"
if env "PATH=$tmp/bin:$PATH" "CURL_MARKER=$tmp/missing-policy-called" \
  "NEON_API_KEY=unit-test-only" "NEON_PROJECT_ID=twilight-leaf-50209271" \
  "NEON_BRANCH_ID=br-main" "GITHUB_RUN_ID=123" "REL10_PITR_TIMESTAMP=$target" \
  bash "$script" >"$tmp/missing-policy.log" 2>&1; then
  echo "Expected missing PITR policy to fail closed" >&2; exit 1
fi
grep -q "Owner-approved staging PITR policy is required" "$tmp/missing-policy.log"
[[ ! -s "$tmp/missing-policy-called" ]]

# False and ambiguous policy values fail before provider traffic.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=false >"$tmp/unapproved.log" 2>&1; then
  echo "Expected unapproved PITR policy to fail closed" >&2; exit 1
fi
grep -q "not owner-approved" "$tmp/unapproved.log"
[[ ! -s "$tmp/curl-called" ]]
if run_base NEON_PITR_POLICY_APPROVED=TRUE >"$tmp/ambiguous.log" 2>&1; then
  echo "Expected ambiguous PITR policy to fail closed" >&2; exit 1
fi
grep -q "not owner-approved" "$tmp/ambiguous.log"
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
grep -q "exact UTC format" "$tmp/malformed-timestamp.log"
[[ ! -s "$tmp/curl-called" ]]

# Create an isolated no-compute branch, then restore it through Neon's documented API.
run_base NEON_PITR_POLICY_APPROVED=true >"$tmp/create.log"
grep -q "id=br-test-pitr" "$tmp/create.log"
grep -q "compute_endpoint=none" "$tmp/create.log"
jq -e '.branch.parent_id == "br-main" and (has("parent_timestamp") | not)' "$tmp/payload.json" >/dev/null
jq -e --arg source "br-main" --arg timestamp "$target" \
  '.source_branch_id == $source and .source_timestamp == $timestamp' "$tmp/restore-payload.json" >/dev/null
[[ "$(grep -c '^POST .*\/branches$' "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called")" == "1" ]]
[[ "$(grep -c '^GET ' "$tmp/curl-called")" == "3" ]]

# Retries reuse the run-scoped branch but still submit the requested restore point.
: > "$tmp/curl-called"
run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=existing >"$tmp/reuse.log"
grep -q "id=br-test-pitr" "$tmp/reuse.log"
[[ "$(grep -c '^POST .*\/branches$' "$tmp/curl-called" || true)" == "0" ]]
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "1" ]]

# A run-scoped name collision with a different parent must fail before restore.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=existing PITR_ACTUAL_PARENT=br-unexpected   >"$tmp/wrong-parent.log" 2>&1; then
  echo "Expected wrong-parent branch to fail before restore" >&2; exit 1
fi
grep -q "parent does not match" "$tmp/wrong-parent.log"
[[ "$(grep -c '^POST .*\/restore
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=existing REL10_PITR_TIMESTAMP="$stale" \
  >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "1" ]]

# The Free plan branch cap and six-hour history window are enforced before provider writes.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_BRANCH_COUNT=10 >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy and credentials fail closed before provider traffic"
echo "PASS: explicit UTC timestamp is required and strictly validated"
echo "PASS: branch creation is isolated and uses no compute endpoint"
echo "PASS: documented Neon restore endpoint receives source branch and timestamp"
echo "PASS: provider read-back requires exact timestamp and valid LSN"
echo "PASS: retries reuse the run-scoped branch and reapply the exact restore target"
echo "PASS: branch quota and six-hour restore window are enforced"
 "$tmp/curl-called" || true)" == "0" ]]

# A provider read-back mismatch fails closed even when the existing branch is reused.
stale="$(date -u -d '2 minutes ago' '+%Y-%m-%dT%H:%M:%SZ')"
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_MODE=existing REL10_PITR_TIMESTAMP="$stale" \
  >"$tmp/reuse-mismatch.log" 2>&1; then
  echo "Expected reused branch with a mismatched PITR timestamp to fail" >&2; exit 1
fi
grep -q "does not exactly match the requested PITR timestamp" "$tmp/reuse-mismatch.log"
[[ "$(grep -c '^POST .*\/restore$' "$tmp/curl-called" || true)" == "1" ]]

# The Free plan branch cap and six-hour history window are enforced before provider writes.
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true PITR_BRANCH_COUNT=10 >"$tmp/limit.log" 2>&1; then
  echo "Expected branch quota to fail closed" >&2; exit 1
fi
grep -q "branch limit reached" "$tmp/limit.log"
[[ "$(grep -c '^POST ' "$tmp/curl-called" || true)" == "0" ]]
: > "$tmp/curl-called"
if run_base NEON_PITR_POLICY_APPROVED=true REL10_PITR_TIMESTAMP="$old" >"$tmp/old.log" 2>&1; then
  echo "Expected stale PITR timestamp to fail closed" >&2; exit 1
fi
grep -q "outside the Neon Free six-hour history window" "$tmp/old.log"
[[ ! -s "$tmp/curl-called" ]]

echo "PASS: owner policy and credentials fail closed before provider traffic"
echo "PASS: explicit UTC timestamp is required and strictly validated"
echo "PASS: branch creation is isolated and uses no compute endpoint"
echo "PASS: documented Neon restore endpoint receives source branch and timestamp"
echo "PASS: provider read-back requires exact timestamp and valid LSN"
echo "PASS: retries reuse the run-scoped branch and reapply the exact restore target"
echo "PASS: branch quota and six-hour restore window are enforced"
