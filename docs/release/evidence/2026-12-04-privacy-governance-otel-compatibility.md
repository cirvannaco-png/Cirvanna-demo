# Privacy Governance OpenTelemetry compatibility — 2026-12-04

## Failure reproduced

Exact-head Privacy Governance CI for PR #389 head `14d4f920276715649e00a71094f0a41c7cddf010` failed 40 of 50 service tests during TestClient requests. The failure was independent of the Supabase provisioning changes.

Root cause from the full traceback:
- Resolved FastAPI: `0.165.1`
- Resolved OpenTelemetry API: `1.46.0`
- FastAPI's native telemetry middleware invokes `opentelemetry._logs.get_logger` with positional instrumenting-library version and logger-provider arguments.
- OpenTelemetry API 1.46.0 changed those parameters to keyword-only, producing `TypeError: get_logger() takes 1 positional argument but 3 positional arguments (and 1 keyword-only argument) were given`.

## Corrective change

The service requirements now constrain the direct OpenTelemetry API dependency to `opentelemetry-api>=1.44,<1.46`, which retains the calling convention expected by the currently resolved FastAPI version. This is a dependency compatibility constraint, not a suppression of telemetry or a test skip.

## Verification

With OpenTelemetry API 1.45.3 installed in the isolated execution box:
- Targeted readiness regression: 1 passed.
- Full Privacy Governance service suite: **50 passed, 3 warnings**.
- No test was skipped or weakened.
- No live provider, managed database, deployment or production operation was performed.

Hosted exact-head CI on the focused PR is still required before integration. The dependency pin is not production certification and does not pass REL-09 or any other release gate by itself.
