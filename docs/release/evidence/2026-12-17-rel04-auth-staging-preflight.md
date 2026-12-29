# REL-04 authentication staging preflight — 17 December 2026

**Schedule owner:** Authentication/identity and server-authoritative authorization  
**Gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**PR head at verification:** `ead3e0fc3bdfc311363b317da0a34580dcb04508`

## Verified repository and CI evidence

- Main ref independently read from GitHub: `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.
- PR #461 targets main, is 22 commits ahead and 0 behind, and has 9 changed paths. GitHub reports it mergeable.
- Exact-head GitHub Actions check runs for `ead3e0fc3bdfc311363b317da0a34580dcb04508`: `bff-tests`, `architecture`, `privacy-governance`, `appearance`, and `build-images` all completed successfully (5/5).
- GitHub review query returned zero submitted reviews. No independent approval exists.
- The PR's diff includes a 14,510-line branch/PR inventory snapshot, so its review surface is materially larger than the authentication implementation. This remains a reviewability concern; no merge is authorized.

## Live staging provider checks

- Supabase project `opmfudcofezmatqqsfho` reports `ACTIVE_HEALTHY`, region `eu-central-1`, PostgreSQL `17.12`.
- Read-only catalog query confirmed the two expected auth roles exist; `cirvanna_bff_auth_runtime` does not exist and no runtime LOGIN principal was found.
- No database writes, role creation, migration, provider configuration change or secret operation was performed.
- Supabase connected tool inventory exposes project/database/auth-related metadata and Edge Function management, but no operation to configure OAuth providers or callbacks. Provider enablement and callback registration remain unverified.
- Render has two connected account links, and account/workspace selection is ambiguous in this session. No Render workspace was selected, service enumerated or deployment action attempted. The earlier absence-of-BFF observation is not re-certified by this run.

## Acceptance decision

REL-04 remains `in_progress` / `IMPLEMENTED-UNVERIFIED`. `verified_commit` remains null. No gate moved to VERIFIED IN STAGING or RELEASED.

Outstanding requirements:
1. Independent security approval for the guarded staging identity provisioning procedure.
2. Authorized creation of the dedicated staging LOGIN principal using a protected secret channel.
3. Actual OAuth provider configuration and approved callback URLs.
4. Unambiguous Render account/workspace selection and confirmed zero-charge runtime plan before any service action.
5. Real provider-issued browser login, refresh, logout, expiry, signing-key rotation, wrong-issuer/audience, subject-mismatch and role-isolation tests against the deployed BFF.
6. Independent security review of the exact candidate and required exact-head CI.

No production deployment, production DB mutation, paid provisioning, live payment, credential disclosure, destructive branch operation or privacy safeguard change occurred. No charge was incurred by the read-only checks.

## Repository inventory observed

All five pages were fetched for both collections:
- Remote branches: 467; unique branch-head SHAs: 462 (five duplicate head references).
- Pull requests: 437; open 19; closed 418; merged 275; closed-unmerged 143.

This is a count snapshot, not a complete unique-commit ancestry/content disposition. The existing detailed 13 December branch snapshot is stale. No branch was deleted or discarded; unresolved unique branch commits remain pending reconciliation.
