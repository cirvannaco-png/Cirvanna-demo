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
output=""
while (($#)); do
  case "$1" in
    --request) method="$2"; shift 2 ;;
    --output) output="$2"; shift 2 ;;
    --write-out) shift 2 ;;
    *) shift ;;
  esac
done
printf '%s\n' "$method" >> "$CURL_MARKER"
if [[ "$method" == "POST" ]]; then
  printf '%s' '{"snapshot":{"id":"snap-test-123"}}' > "$output"
  printf '201'
else
  printf '%s' '{"snapshots":[{"id":"snap-test-123","source_branch_id":"br-test-123"}]}' > "$output"
  printf '200'
fi
CURL
chmod +x "$tmp/bin/curl"

common_env=(
  "PATH=$tmp/bin:$PATH"
  "CURL_MARKER=$tmp/curl-called"
  "NEON_API_KEY=unit-test-only"
  "NEON_PROJECT_ID=twilight-leaf-50209271"
  "NEON_BRANCH_ID=br-test-123"
  "NEON_SNAPSHOT_RETENTION_SECONDS=604800"
  "GITHUB_RUN_ID=123"
  "GITHUB_RUN_ATTEMPT=1"
)

if env "${common_env[@]}" NEON_SNAPSHOT_POLICY_APPROVED=false \
  bash "$root/scripts/ops/create_neon_recovery_snapshot.sh" >"$tmp/negative.log" 2>&1; then
  echo "Expected unapproved policy to fail closed" >&2
  exit 1
fi
grep -q "not owner-approved" "$tmp/negative.log"
[[ ! -e "$tmp/curl-called" ]] || { echo "Provider request ran before policy approval" >&2; exit 1; }

env "${common_env[@]}" NEON_SNAPSHOT_POLICY_APPROVED=true \
  bash "$root/scripts/ops/create_neon_recovery_snapshot.sh" >"$tmp/positive.log"
grep -q "id=snap-test-123" "$tmp/positive.log"
grep -q "source_branch=br-test-123" "$tmp/positive.log"
[[ "$(cat "$tmp/curl-called")" == $'POST\nGET' ]] || { echo "Expected one create and one inventory verification request" >&2; exit 1; }

echo "PASS: unapproved policy fails closed without provider traffic"
echo "PASS: approved policy creates and verifies the exact source-branch snapshot"
