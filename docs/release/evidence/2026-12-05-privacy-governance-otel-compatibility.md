# Privacy Governance OpenTelemetry compatibility — 2026-12-05

**Scope:** exact dependency compatibility fix carried into the Supabase provisioning candidate so its Privacy Governance workflow can validate the combined branch.

## Reproduced failure

The Privacy Governance workflow on the Supabase provisioning branch failed 40 of 50 tests. The traceback consistently reported:

`TypeError: get_logger() takes 1 positional argument but 3 positional arguments (and 1 keyword-only argument) were given`

Resolved versions were FastAPI 0.165.1 and OpenTelemetry API 1.46.0. FastAPI's telemetry middleware invokes `get_logger` with positional instrumenting-library version and logger-provider arguments; OpenTelemetry API 1.46.0 made those parameters keyword-only.

## Corrective change

Pin the direct API dependency to `opentelemetry-api>=1.44,<1.46`, retaining the calling convention used by the current FastAPI dependency. This does not disable telemetry or skip tests.

## Verification boundary

The focused dependency-fix PR #395 records an isolated run with OpenTelemetry API 1.45.3: targeted regression passed and the full Privacy Governance suite passed 50/50 (three deprecation warnings). The Supabase provisioning branch's exact-head Privacy Governance workflow failed before this dependency fix was included; rerun exact-head CI after this commit.

No staging database, provider, secret, or deployment operation is performed by this dependency change. It does not pass REL-03 or REL-09.
