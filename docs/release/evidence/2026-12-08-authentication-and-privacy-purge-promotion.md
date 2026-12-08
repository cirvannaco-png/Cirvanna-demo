# 2026-12-08 authentication and privacy deletion promotion evidence

**Scope:** code-level promotion on the Cirvanna mainline only. This record does not certify staging or production acceptance.

## Mainline changes

- PR #447 merged as `4002dd08e8c3d40d7cdbf7a340e08d8f05ddcf78`: persist refresh-session revocation when a refreshed token has a subject mismatch. The fix commits revocation before returning the authentication failure.
- PR #446 merged as `9b64f37379268c84a69c235c43e85b70c13fbf66`: durable tombstone-first asset deletion, provider purge attempt/completion tracking, retry reconciliation, and endpoint completion markers.
- PR #448 merged as `9cdaf1bbe05590fd543bd21c951e73164afba612`: scheduled purge workers now claim bounded batches using PostgreSQL `FOR UPDATE SKIP LOCKED` plus a persisted, expiring lease, reducing duplicate concurrent worker processing. Failed items release their lease; crashed workers become eligible after lease expiry.

## Verification

- PR #447 exact-head workflows passed: Architecture Validation, Marketplace BFF checks, Privacy Governance Service checks, and Container image builds. All four corresponding post-merge main workflows completed successfully.
- PR #446 exact-head workflows passed: Architecture Validation, Privacy Governance Service checks, Private Asset/Virtual Try-On checks, and Container image builds. All four corresponding post-merge main workflows completed successfully.
- PR #448 exact-head workflows passed: Appearance look-session checks, Privacy Governance Service checks, Private Asset/Virtual Try-On checks, Architecture Validation, and Container image builds.
- Post-merge main workflows for #448 were still running at the time this record was authored. They must be verified separately before declaring post-merge CI complete.

## Gate movement and limits

- REL-04 remains **in_progress**: session revocation hardening is merged, but real provider-issued browser login/refresh/logout, key rotation, issuer/audience validation and role isolation are not certified by this code change.
- REL-09 remains **in_progress**: deletion tombstone and purge retry code is merged, but consent revocation, provider propagation, replicas, backups, caches, CDN, tenant isolation, deployed runtime credentials and independent privacy verification remain outstanding.
- REL-14 remains **in_progress**: scheduled purge concurrency control strengthens the deletion lifecycle, but licensed masking attestation, real staging provider propagation, rights intake, guardian/minor safeguards and independent end-to-end route assessment remain outstanding.

No staging migration or provider operation was executed by this promotion. No production database, deployment, payment, or user data was mutated. The three gate statuses are not changed to passed; the fixed 23-gate denominator and acceptance criteria are unchanged.
