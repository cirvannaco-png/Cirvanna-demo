# REL-04 implementation promotion evidence — 2026-12-07

## Decision
Promote REL-04 from BLOCKED to IN_PROGRESS. This records an active, CI-verified implementation candidate only. It is not a gate pass and does not authorize public sign-in.

## Candidate
- Pull request: #425 — https://github.com/cirvannaco-png/Cirvanna-demo/pull/425
- Branch: `fix/rel04-jwks-client-binding-2026-12-07`
- Exact PR head: `c2e22cafa9ba68fbb38a354ec9c32b07a874f4bf`
- Base/main: `57069471b1cc4992446bd91f5568cae5b3af6af1`
- Compare: 13 commits ahead, 0 behind; 6 changed paths.

## Implemented and verified
- JWKS key-client cache is bound to the exact configured JWKS URL and recreated when the project URL changes.
- Authorization roles are derived only from signed Supabase `app_metadata.app_role`; user-editable `user_metadata` and unscoped claims are ignored; malformed metadata and unknown roles fail closed.
- Regression tests cover issuer/JWKS rotation, wrong audience, role spoofing, malformed metadata and default-customer behavior.
- PostgreSQL 17 CI readiness now waits for initialization completion and a successful SQL probe.

Exact-head GitHub Actions completed successfully (5/5):
- Marketplace BFF checks
- Architecture validation
- Privacy Governance Service checks
- Appearance look-session checks
- Container image builds

The code-head report records 211 Marketplace BFF tests passing and migration/RLS/grant/rollback/reapplication checks passing. No local execution is claimed in this evidence.

## Outstanding acceptance
- No independent APPROVED review is recorded.
- Supabase provider configuration and server-side role issuance are not verified.
- Dedicated least-privilege BFF LOGIN and session-encryption key are absent.
- No deployed BFF runtime or provider-issued browser login/refresh/logout/expiry/key-rotation E2E is verified.
- No verified zero-charge deployment target has been selected.

## Gate boundary
REL-04 is IN_PROGRESS / IMPLEMENTED-UNVERIFIED. Keep public sign-in disabled until real-provider browser lifecycle, issuer/audience, role-isolation and independent security acceptance are complete. `verified_commit` remains null.
