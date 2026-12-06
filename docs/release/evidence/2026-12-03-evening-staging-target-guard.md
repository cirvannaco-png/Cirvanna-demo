# Supabase staging connection-target guard — 2026-12-03 evening

**Repository:** cirvannaco-png/Cirvanna-demo  
**Canonical main:** 39cf322024b649ee370eadf064a5e6270a018332  
**PR:** https://github.com/cirvannaco-png/Cirvanna-demo/pull/389  
**Exact candidate:** f3c288010b8fac91dbf0bcdd9fa6411f8e43fb34  
**Observed:** 2026-12-03 21:03 Africa/Nairobi  
**Classification:** code and test evidence only; no staging mutation or release-gate promotion

## Change

The staging LOGIN provisioning script now pins the approved Supabase staging hostname and database target; rejects nonstandard PostgreSQL ports; parses connection options strictly and requires exactly one explicit sslmode=require or sslmode=verify-full; rejects duplicate TLS parameters and all unreviewed URL query parameters, including hostaddr; and removes inherited PGHOSTADDR, PGSERVICE and PGSERVICEFILE so libpq cannot silently redirect the connection through environment or service-file overrides.

This closes a target-confusion path in which a correctly pinned PGHOST could otherwise be bypassed by libpq's PGHOSTADDR or service configuration.

## Verification

- python3 -m unittest tests.ops.test_supabase_target_guard -v: 9/9 passed.
- python3 -m compileall -q scripts/ops/provision_supabase_staging_logins.py tests/ops/test_supabase_target_guard.py: passed.
- git diff --check: passed.
- Exact-head hosted workflows for f3c288010b8fac91dbf0bcdd9fa6411f8e43fb34: Architecture validation, Supabase service LOGIN provisioning contracts, Privacy Governance — 3/3 successful.

## Provider and safety boundary

No psql connection to staging was made in this run. No DDL/DML, role creation, password generation, secret binding, production mutation, paid provisioning or deployment occurred. The tests are local/unit and hosted disposable-PostgreSQL contract evidence; they do not prove live staging access or runtime connectivity.

The staging procedure still requires independent security approval and explicit authorization by the staging operator. Secrets must be entered through the approved secret manager and must never be placed in Git, logs or this evidence file.

## Release ledger

REL-03 (managed database migrations/restore) and REL-09 (security/privacy) remain blocked. This evidence supports review of the connection-target guard only. It does not pass either gate. The fixed denominator remains 23 required gates; 0 passed / 23 blocked.
