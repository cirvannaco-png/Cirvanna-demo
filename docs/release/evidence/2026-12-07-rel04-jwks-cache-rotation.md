# REL-04 authentication identity evidence — 2026-12-07

## Session ownership
- Schedule owner: midday authentication/identity workstream
- Exclusive gate: REL-04 — Real OIDC identity and browser session lifecycle
- Status: IMPLEMENTED-UNVERIFIED; release-gate status remains BLOCKED
- Base/main SHA at session start: 57069471b1cc4992446bd91f5568cae5b3af6af1

## Existing implementation inspected
The mainline Marketplace BFF already implements Supabase Auth PKCE for Google, Apple and Microsoft/Azure, one-time server-side OAuth state and verifier consumption, an HttpOnly Secure __Host- session cookie, encrypted server-side access/refresh token storage, refresh-token rotation, local logout revocation, and JWT verification against a configured Supabase issuer, audience and JWKS endpoint.

The readiness check already fails closed when its private session database, encryption key, JWKS, configured provider flags, or email-delivery smoke-test setting is absent. This code is not proof that provider credentials or a public BFF deployment exist.

## Change in this session
- services/marketplace-bff/app/auth_sessions.py: bind the cached PyJWKClient instance to the exact configured JWKS URL. If the configured Supabase project/JWKS URL changes during a rolling configuration rotation, the verifier now constructs a new key client rather than reusing a client tied to the prior project.
- services/marketplace-bff/tests/test_auth_sessions.py: add a regression test proving the key client is recreated when the configured issuer/JWKS URL changes, plus negative JWT tests for wrong audience (401) and an untrusted application role (403).

Candidate branch: fix/rel04-jwks-client-binding-2026-12-07
Implementation commit: 22345871fde9738987c3f243c178312746207df8
Regression-test commit: a96807e36f6b99081cbacc5378a320ba82be36f0

## Verification boundary
- The code-only change initially compared 2 commits ahead / 0 behind. The complete PR #425 currently compares 6 commits ahead / 0 behind main across 5 paths.
- Prior exact PR head 25c22acb22724426aacbecb38378eff08feb534f passed Marketplace BFF checks (206 tests), Architecture validation, Privacy Governance and Appearance look-session checks; container image build was still in progress at the last observation. A second JWT negative-test increment is now on head 41a8170a28c43e1c67215db2ab5391676eadcfcd; its exact-head CI must be rechecked.
- Live Supabase project inspection: cirvanna-staging, opmfudcofezmatqqsfho, eu-central-1, ACTIVE_HEALTHY, PostgreSQL 17.12.
- The available Supabase project metadata does not expose Auth provider secrets or configured Google/Apple/Azure provider state. The BFF runtime is not deployed in the inspected Render workspace; only the existing catalog service is present.
- No real provider-issued browser login, refresh, logout, expiry, signing-key rotation, wrong-issuer/audience, or role-isolation E2E was executed.
- No database mutation, secret write, paid provisioning, deployment, live payment, or privacy-control change occurred.

## Gate decision
REL-04 remains BLOCKED. This change improves key-client correctness under a project/JWKS configuration rotation, but it does not satisfy the gate's real-provider and browser-session lifecycle acceptance criteria.

## Smallest external dependency
Provide approved Supabase Auth provider configuration (Google, Apple and Azure credentials/callback allowlists), a dedicated least-privilege BFF auth-session database LOGIN and encryption key through the approved secret manager, and a zero-cost-confirmed BFF runtime target. Then run provider-issued browser E2E and the complete negative/rotation/role-isolation matrix. Secrets must not be pasted into chat.

## Next implementation target
Verify the exact-head hosted auth tests, then qualify the real Supabase provider settings and a no-cost BFF staging deployment without enabling public sign-in until the security review and acceptance suite pass.