# REL-03 staging runtime-login provisioning preflight — 2026-12-07

**Status:** preparation complete; authenticated deletion execution remains blocked.  
**Scope:** Cirvanna Supabase staging only.  
**Project ref:** `opmfudcofezmatqqsfho`  
**Region:** `eu-central-1` (Frankfurt)  
**Database:** PostgreSQL 17.12

## Live provider observations

The Supabase project is active/healthy. The provider migration inventory returns 23 applied migrations, ending at `20261125170001` (`bff_0001_auth_private_sessions`). The migration chain includes the Identity Learning and Twin Registry runtime grants/private RLS work, consent revocation outboxes, Twin Registry deletion outbox, and BFF Auth private sessions.

The current role catalog query confirms the three service privilege roles and three application group roles exist. All six have NOLOGIN and all escalation flags disabled. A separate `pg_auth_members` query confirms exactly these memberships:

| Application group | Service privilege group | ADMIN | INHERIT | SET |
|---|---|---:|---:|---:|
| `identity_learning_app` | `identity_learning_service` | false | true | true |
| `twin_registry_app` | `twin_registry_service` | false | true | true |
| `cirvanna_bff_auth_app` | `cirvanna_bff_auth` | false | true | true |

The three intended LOGIN roles are absent:
- `cirvanna_identity_learning_login`
- `cirvanna_twin_registry_login`
- `cirvanna_bff_auth_login`

This confirms the reviewed provisioning SQL preconditions match the live staging role graph. It does **not** confirm the credentials have been provisioned.

The four deletion/revocation tables remain empty:
- `identity_private.identity_tal_deletion_receipts`
- `twin_private.twin_registry_deletion_outbox`
- `identity_private.identity_consent_revocation_outbox`
- `identity_private.identity_cil_provider_consent_revocation_outbox`

No synthetic deletion request was submitted. No real data was deleted. No staging credentials or service secrets were changed.

## Mainline PR and CI evidence

The guarded provisioning implementation was copied as five focused files onto a new branch created from main, avoiding the older branch's unrelated 36-commit history and 3-commit divergence.

PR: [#405](https://github.com/cirvannaco-png/Cirvanna-demo/pull/405)

At the recorded head `9b73d88c5383e82b537f2575cd7952e10df9eb9c`:
- Architecture validation: completed successfully.
- Supabase service LOGIN provisioning contracts: completed successfully, including disposable PostgreSQL 17 integration checks and the target-guard unit tests.
- Privacy Governance Service checks: still running at the last poll; no pass is claimed.
- Independent review: none recorded.
- PR is mergeable according to GitHub, but not approved.

Main advanced to `72ed21afe22dc43180dbcd580a24c3637205a969` during this work, one commit after the new branch's original fork point. The PR's changed-file set is limited to the five staging-login files; no unrelated mainline history is imported. Recheck merge base and all required checks immediately before any merge.

## Why the gate is still blocked

1. No approved secret-manager/operator channel is available here to enter three unique credentials without exposing them in SQL text, chat, Git, shell history or CI logs.
2. The SQL procedure uses interactive `psql \\password` prompts and keeps principals NOLOGIN until all password prompts succeed. The Supabase SQL connector cannot execute psql meta-commands, so it is not a safe substitute.
3. Render's environment update attempt for a branch-specific secret was rejected by platform safety checks; no service environment variable was changed and no deployment occurred.
4. The Render workspace currently exposes only the Catalog service; deployed Identity Learning, Twin Registry and BFF Auth workers/services were not found in the inspected workspace.
5. Independent security review has not been obtained. The earlier #389 comment was authored by the repository owner and explicitly was not an independent approval.
6. Authenticated deletion/revocation worker execution, retries/idempotency, receipts, cross-service denial probes and app recovery against the isolated restored DB remain unverified.

## Next actions to finish REL-03

- Obtain an independent security reviewer and approve the exact PR head.
- Run the guarded wrapper from a trusted operator host using the secret manager; never paste connection URIs or passwords into ChatGPT or Git.
- Verify each LOGIN principal's role attributes, single direct membership, effective schema/table grants and positive/negative cross-service probes.
- Bind each unique credential to its matching deployed service using a secret manager; verify the live deployed connection identity.
- Run synthetic deletion/revocation tests through authenticated service paths; verify idempotency, retries, terminal state, immutable receipt and no cross-service access.
- Restore into isolated database and verify application health and business-data invariants; retain measured RPO/RTO evidence.

**Acceptance:** This record is evidence of the live preflight and CI checks only. REL-03 remains blocked and must not be marked passed.


## Additional read-only cross-schema privilege verification

A live `has_schema_privilege` matrix was executed for each of the three existing service privilege groups against all three private schemas. The results are strictly isolated:

| Service privilege group | `auth_private` USAGE | `identity_private` USAGE | `twin_private` USAGE |
|---|---:|---:|---:|
| `cirvanna_bff_auth` | true | false | false |
| `identity_learning_service` | false | true | false |
| `twin_registry_service` | false | false | true |

All three groups have CREATE=false on all three schemas. This supports the intended schema boundary at the privilege-group layer. It is still a metadata privilege check, not a login-based positive/negative SQL probe; dedicated LOGIN principals remain absent, so actual connection-level isolation is untested.

The catalog also confirms RLS is enabled on all 16 private tables and FORCE RLS is false on all 16. The tables are owned by `postgres`. Runtime identities must therefore not be table owners and must not have BYPASSRLS; the owner connection must not be used by any service. No DDL/DML was run.
