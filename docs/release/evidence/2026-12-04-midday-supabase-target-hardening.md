# Midday production-readiness execution — 2026-12-04

**Observed:** 2026-12-04 06:18–06:30 Africa/Nairobi (03:18–03:30 UTC)  
**Canonical main:** `39cf322024b649ee370eadf064a5e6270a018332`  
**Scope:** staging LOGIN provisioning hardening, exact-head verification, branch/PR reconciliation.  
**Classification:** implementation and CI evidence only; no production acceptance.

## Implementation completed — PR #389

Updated `scripts/ops/provision_supabase_staging_logins.py` and `tests/ops/test_supabase_target_guard.py` on the existing focused branch.

Commits:
- `4abc01c655d8298627ffc91f990cb129f1809bb0` — require `sslmode=verify-full`; remove inherited libpq routing, TLS trust/client identity and session-option overrides.
- `58470d97072aa639a367b54f5af1bdb0bdba0dd2` — regression tests for verified TLS and environment sanitization.

Security properties:
- The target project ref and database hostname remain pinned.
- Only the direct PostgreSQL port 5432 and exactly one `sslmode=verify-full` option are accepted.
- `sslmode=require` is rejected because encryption without hostname/certificate verification is insufficient for an operator provisioning connection.
- Inherited `PGHOSTADDR`, service-file routing, custom TLS root/CRL/client certificate/key, `PGOPTIONS`, channel-binding and target-session attributes are removed before launching psql.
- Credentials remain absent from logs and the raw connection URL is not forwarded to the child process.

Local verification: **10/10 unittest cases passed** on the exact updated source/test content. The cases cover correct staging target, wrong project, wrong host, wrong database, missing/weak TLS, duplicate TLS parameters, unreviewed URL options, nonstandard port, and inherited libpq overrides.

Exact-head hosted CI for `58470d97072aa639a367b54f5af1bdb0bdba0dd2`:
- Architecture validation — success: https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47258415430
- Supabase service LOGIN provisioning contracts — success: https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47258415549
- Privacy Governance Service checks — success: https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47258415563

**3/3 exact-head workflows passed.** This is code/contract evidence, not a live staging connection or provider mutation.

## Current repository reconciliation

- Remote branch pages: 100 + 100 + 100 + 82 = **382** unique branches.
- Pull requests: **356** total; **5 open**, **225 merged**, **126 closed unmerged**.
- Open PRs:
  - #365 — `f7630bb8c23c82699cef0052561802fed95047c6`; 86 ahead / 2 behind main; draft; merge conflict/divergence remains.
  - #388 — `c1bada3d1c2f2e8803cd29cb877707c22831e022`; 49 ahead / 0 behind main; reconciliation PR.
  - #389 — `58470d97072aa639a367b54f5af1bdb0bdba0dd2`; 28 ahead / 0 behind main; provisioning PR.
  - #390 — `dcf8396d9610ee67dc7a5bd4a62844ea4cbbc2ec`; 6 child commits / 0 behind parent #365; keep dependent.
  - #394 — `56d9950e817b3a3a25483db693de29c3f7bd5a5e`; 1 ahead / 0 behind main; documentation-only research dossier, no model selected or promoted.

The exact branch-name inventory was retrieved from all four pages. The known branch register currently accounts for 382 branch records. The open PR unique-commit ledger must be refreshed to 170 commits (86 + 49 + 28 + 6 child-only + 1), with no overlap between the PR-specific SHA sets. The repository-wide unique-commit total remains incomplete because 96 pending branch histories and 102 closed-unmerged PR histories still require SHA enumeration.

## Production and safety boundaries

- Fixed acceptance denominator: **23**.
- Passed: **0**. Blocked: **23**. Gate movement: **none**.
- Supabase staging provisioning was not executed; no DDL/DML, role creation, password generation, secret binding or service connection was performed.
- No production deployment, paid provisioning, production database mutation, live payment or Shopify mutation occurred.
- No GPU inference was executed.
- Click It remains disabled until its privacy requirements are independently satisfied. Look It remains separate. CAL, consent, age evidence, masking and deletion safeguards remain unchanged.
- No independent APPROVED review was recorded on the five open PRs.
- Main was not changed.

## Next actions

1. Obtain independent security review of the exact #389 head.
2. Only after review, obtain explicit staging-operator authorization and run the guarded procedure against the pinned staging project through the approved secret manager.
3. Verify the three service connections and positive/negative cross-schema access, then complete backup/restore and deployed connection evidence.
4. Resolve #365's two-commit divergence from main without force-pushing; keep #390 dependent on its parent.
5. Continue enumerating the 96 pending branch histories and 102 closed-unmerged PR commit sets.