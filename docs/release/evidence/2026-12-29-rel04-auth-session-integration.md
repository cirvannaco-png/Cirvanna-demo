# REL-04 authentication session integration — 29 December 2026

Canonical main: 399ba6c32df7292fa30ed73b2e78dd2113eaa3d5
Schedule owner: Authentication, identity and server-authoritative authorization
Gate: REL-04 — real OIDC identity and browser session lifecycle
Gate state: in_progress / IMPLEMENTED-UNVERIFIED
verified_commit: null (unchanged)

## Defect found during hostile review

The BFF runtime guard expected cirvanna_bff_auth_runtime, but the existing operator-run staging provisioning script services/supabase-operations/provision-staging-service-logins.sql creates cirvanna_bff_auth_login and grants cirvanna_bff_auth_app to that LOGIN. Provisioning the documented script would therefore have left every BFF database acquisition rejected. The code, integration test and disposable CI role setup now use the existing canonical cirvanna_bff_auth_login identity and its cirvanna_bff_auth_app membership. No new role naming scheme or provisioning architecture was introduced.

## Implementation

- Updated the auth-session pool's expected principal to cirvanna_bff_auth_login.
- Updated the real PostgreSQL pool integration test to create the same LOGIN and grant the same app group used by the existing provisioning script.
- The integration test verifies the pool setup callback runs on repeated real pool acquisitions, rejects a privileged non-runtime login, and checks the runtime LOGIN is non-superuser, cannot create databases/roles, cannot replicate, cannot bypass RLS, inherits exactly one expected app-group membership, and has safe membership options.
- The test harness disables TLS only for its isolated loopback PostgreSQL connection while asserting the production pool still requests ssl=True; the existing TLS regression coverage remains intact.
- Updated the Marketplace BFF GitHub Actions workflow to execute this integration test after private-schema/RLS/grant/rollback/re-application checks.

## Additional hostile-review finding: email magic-link login CSRF

The email callback previously exempted the email provider from the initiating-browser state cookie. A recipient could therefore be sent a magic link for an attacker-controlled account and be logged into that account by clicking a forwarded link. The existing same-origin middleware already rejects cross-origin POSTs to /auth/*; the missing control was binding the callback itself to the browser that initiated email/start.

The current PR changes set the same HttpOnly, Secure, SameSite=Lax state cookie on /auth/email/start, require an exact match before consuming any email callback state, and clear the cookie after successful session creation. This intentionally requires the email link to be opened in the browser that initiated the login; cross-device link completion must restart the flow in the destination browser. Regression tests cover cookie issuance, callback rejection without consuming state, successful same-browser completion and cross-origin email-start rejection. Fresh exact-head CI is pending for these changes.

## Evidence

- Previous exact code head 653fea5583fe71df7154dfe6e0df18ea8a24589b: Marketplace BFF job passed with 230 tests, plus 2 real-PostgreSQL pool integration tests; private schema/RLS/grants/rollback/re-application and Python compile passed. Architecture, Privacy Governance and Appearance workflows passed. Container image build was still running at the last poll.
- The role-name correction and least-privilege assertions are committed together with this evidence record; fresh exact-head CI is triggered by the resulting PR head. Do not carry forward the previous head's results as final verification.
- Local clone/tests were not run because the execution container could not resolve GitHub DNS.
- The asyncpg setup callback is invoked for each pool acquisition; see the upstream asyncpg pool documentation and implementation. No deployed BFF transaction is claimed.

## Provider and deployment preflight

- Supabase organization is on the Free plan. This organization currently has two ACTIVE_HEALTHY projects (cirvanna-staging and pamasmma-staging) and one inactive project; no new project was created.
- Read-only staging catalog inspection shows cirvanna_bff_auth and cirvanna_bff_auth_app are NOLOGIN; cirvanna_bff_auth_login is absent. No staging role or credential was created.
- Supabase management tools do not expose OAuth provider enablement/client-secret/callback configuration; provider configuration remains unverified.
- The Cirvanna Render workspace contains nine web services and no Marketplace BFF. The existing Catalog staging service is Free. Render's official Free-service documentation explicitly says Free web services are not for production and describes 15-minute idle spin-down, cold starts and usage limits. No BFF service was provisioned or deployed.
- No paid resource, production deployment, production database mutation, staging database mutation, live payment or secret disclosure occurred.

## Branch and PR reconciliation

- Fully paginated inventory: 471 remote branch refs, 466 unique branch-head SHAs; 441 pull requests (23 open, 418 closed; 275 merged, 143 closed-unmerged).
- Current REL-04 PR: #461, base main, active owner cirvannaco-png; this schedule owns REL-04. The PR contains a 14,510-line historical inventory snapshot, so its overall review surface remains much broader than the code slice.
- Legacy REL-04 branches are preserved; several remain diverged from main and require full commit/content mapping. No branch was deleted, force-pushed or discarded. Exact unique-commit reconciliation across all 466 branch heads is not complete; no complete count of unique commits is claimed.
- Other schedule ownership is unchanged: REL-10 remains on its separate active PR #468; privacy/deletion remains on #478 and related PRs. No work was performed on those gates.

## Review and acceptance

- Code-level review traced all auth-session database callers through the single guarded pool and reviewed PKCE state consumption, browser binding, JWT issuer/audience/JWKS verification, server-controlled app-role extraction, refresh serialization, subject-mismatch revocation and logout.
- No independent security review is recorded. This execution-agent review is not independent approval.
- REL-04 remains in_progress; no verified_commit, staging verification or release acceptance is claimed. Do not merge until independent review, approved provider configuration, protected staging LOGIN provisioning, zero-charge runtime confirmation and provider-issued browser E2E all pass.

## Next action

Complete the approved staging identity/provider setup and provider-issued browser lifecycle verification after independent security review and protected credential provisioning.
