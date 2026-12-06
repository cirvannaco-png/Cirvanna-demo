# Daily 23-gate execution matrix — 2026-12-06 evening

**Observed:** 2026-12-06 22:50 Africa/Nairobi
**Canonical main:** `39cf322024b649ee370eadf064a5e6270a018332`  
**Fixed denominator:** 23 required gates  
**Mainline acceptance:** 0 passed / 23 blocked.  
**Working ledger:** 0 passed / 15 blocked / 8 in progress. REL-23 remains in progress; no gate passed. This is an activity ledger, not production acceptance.

| Gate | Concrete action and evidence assessed today | Status | Owner / dependency | Next action |
|---|---|---|---|---|
| REL-01 | Main exact-SHA Architecture workflow 46951237427 succeeded. PR #397 exact-head CI 7/7; PR #389 4/4. No strict source-lineage audit on a release candidate. | BLOCKED | Release engineer; exact candidate and strict lineage | Run all required workflows and strict lineage audit on one candidate SHA |
| REL-02 | Rechecked infrastructure prerequisites. Existing Neon staging is free-plan; no owner-approved backup policy/RPO/RTO/alert ownership or production workspace approval. | BLOCKED | Platform owner / budget approver | Approve canonical host, region, budget, recovery and alert owners |
| REL-03 | Created Neon staging snapshot `snap-sweet-silence-bhx5udex` and restored with `finalize=false` to isolated ready branch `br-late-sun-bhwzoy9y`. Compared all 11 databases: 82/82 table row counts, 257 indexes, 301 constraints and 10 triggers matched; all 301 constraints and 46 FKs validated. Catalog/Commerce/CIL revisions match. Supabase staging has 23 migrations, 16/16 private tables with RLS and 16 policies; six service group roles remain NOLOGIN. On the restored branch, Catalog/Commerce runtime LOGINs executed positive fixture transactions with rollback; negative variant-reservation bounds, zero order-item quantity, duplicate webhook ID and duplicate order idempotency tests were rejected; CAL audit UPDATE/DELETE triggers rejected attempts. No fixture rows persisted. These are schema-level tests, not real service/provider transactions. | IN_PROGRESS | Database/reliability owner; independent security review, dedicated Supabase LOGINs/secrets/connections, production-like order/payment/inventory provider evidence, snapshot encryption attestation | Obtain independent review; provision approved staging runtime identities through guarded secret manager; run real service/provider order/payment/inventory reconciliation and obtain snapshot-specific encryption evidence |
| REL-04 | Rechecked provider-issued OIDC lifecycle criteria; no new live issuer/login/refresh/logout/rotation evidence. | BLOCKED | Identity/security owner; approved OIDC provider | Execute provider-issued browser lifecycle and negative-token tests |
| REL-05 | No Stripe transaction or webhook test executed; test-mode-only restriction retained. | BLOCKED | Commerce/payment owner; Stripe test credentials | Execute idempotent test-mode payment, invalid/duplicate webhook and reconciliation suite |
| REL-06 | No new approved merchant/KYC/inventory source, freshness or oversell evidence. | BLOCKED | Marketplace operations owner | Verify real merchant and inventory provider lifecycle |
| REL-07 | CAL acceptance reviewed; no deployed current-main cross-surface SHOW/BLOCK/REVIEW journey or immutable purchase-receipt E2E. | BLOCKED | Decision-platform owner; deployed service identities | Run current-main CAL route and receipt immutability E2E |
| REL-08 | Rechecked #394 research boundary; dossier is not a licensed safety/FCI provider execution or independent validation report. | IN_PROGRESS | Model validation owner; provider licence, corpus, independent assessor | Run pinned provider on approved corpus with calibration/subgroup/failure report |
| REL-09 | PR #389 exact-head provisioning/Privacy Governance CI 4/4; #395 compatibility CI 3/3. These are code checks. Appearance deletion workflow still requires protected provider URL/token; no deletion executed. | IN_PROGRESS | Security/privacy owner; independent review and provider secrets | Complete independent review and real consent/deletion/revocation propagation |
| REL-10 | PR #396 adds a guarded staging snapshot automation slice: daily 03:00 UTC GitHub Actions workflow (dormant until explicit owner approval), Neon API snapshot creation plus inventory verification, and reproducible fail-closed/API-contract tests. Exact PR head 50dbcd2e614dcac4aee49c9cd794d046026a8ccb, 8 ahead / 1 behind current main b1616c75773b5478d8e79cd36a2bcc06c5054d16, 4 changed paths, mergeable=true. Hosted exact-head Architecture validation and REL-10 workflow test job passed (runs 47693915834 and 47693915870); in run 47693915870 the actual staging-snapshot job was skipped because owner policy approval was not configured. Live Neon free_v3 project has 3 branches, 1 manual snapshot belonging to REL-03, empty native schedule; set_snapshot_schedule returned 404 because schedule creation is not enabled. No REL-10 snapshot/restore or rollback was performed. | BLOCKED | Service operations owner / database-reliability owner; Neon project-scoped API secret, explicit daily-frequency/retention policy, RPO/RTO, named independent approver | Configure NEON_API_KEY, approve daily schedule and set retention variables; then run the staging snapshot workflow and isolated restore/recovery drill; assign on-call and exercise exact-candidate rollback/alert route |
| REL-11 | No exact-current-main deployed identity-to-commerce-to-CAL journey or redacted E2E evidence. | BLOCKED | QA/release owner; canonical deployed graph | Run deployed positive/negative/failure journey tied to candidate SHA |
| REL-12 | No signed capability/launch scope approval. Visual dossier and CI do not qualify Twin, Try-On, Click It or Look It. | BLOCKED | Product/risk approver | Sign evidence-based live/limited/unavailable/deferred scope |
| REL-13 | No real trusted FX/tax/fulfilment quote, market revalidation or order-bound booking executed. | BLOCKED | Commerce/marketplace owner; market providers | Run provider-backed market quote/revalidation/booking in staging |
| REL-14 | Reconfirmed Click It remains disabled; #365 remains draft/diverged and unreviewed. No masking-route assessment or child-safety independent acceptance. | IN_PROGRESS | Security/privacy owner; licensed masker and independent assessor | Keep disabled; complete route inventory, mask/deletion tests and assessor report |
| REL-15 | No untouched human-reviewed holdout or calibrated decision-quality report. #394 is research only. | BLOCKED | Decision/model-risk owner; human qrels and consented outcomes | Run preregistered matched evaluation with uncertainty/subgroup analysis |
| REL-16 | No canonical full-service current-main deployment, immutable image digest inventory or rollback evidence. | BLOCKED | Platform/SRE owner; infrastructure approval | Deploy approved staging graph only after authorization; verify rollback |
| REL-17 | No deployed Twin Registry/Asset/Consent runtime chain or validated licensed full-body representation. | IN_PROGRESS | Twin/privacy/platform owner; real LOGINs, private asset storage and licensed model | Verify create/read/revoke/delete and independent representation quality |
| REL-18 | Look It remains separate from Click It. Existing route-containment evidence was reviewed; no new real service-identity consent revocation E2E. | IN_PROGRESS | Identity/Marketplace/Privacy owners; deployed BFF and consent identities | Run subject/bundle/scope/expiry/revocation test; suppress results on cleanup failure |
| REL-19 | No verified separate brand/distributor tenants, member isolation or event-backed dashboard evidence. | BLOCKED | Partner platform / marketplace operations owner | Verify distinct tenant membership, invitations, revocation and RLS |
| REL-20 | No trusted consented recommendation-outcome adapter or 30-contributor cohort evidence. | BLOCKED | Identity/CAL/CIL governance owner | Run consent, idempotency, revocation, cohort suppression and CAL retrieval E2E |
| REL-21 | No deployed cross-user-safe PNELLY wardrobe-to-three-look-to-Try-On journey or persistent rotation evidence. | IN_PROGRESS | Product/recommendation/identity owners; live Identity/Commerce/CAL services | Execute subject-bound wardrobe discovery and CAL-gated three-look flow |
| REL-22 | No provider-authenticated merchant verification or order-bound fulfilment booking/tracking/cancellation/reconciliation. | BLOCKED | Commerce/merchant/logistics owner | Execute approved provider verification and idempotent fulfilment lifecycle |
| REL-23 | PR #397 now requires `OTEL_EXPORTER_OTLP_ALLOWED_HOSTS`: exact DNS hostname allowlist, no wildcards/ports/URL entries/duplicates; configured HTTPS endpoint must match before exporter initialization. Regression coverage added for exact match, mismatch, malformed allowlist and fail-closed startup. Latest head `7e2c4ef937c57f9fef67c877ec1ae850520490b2`, 14 ahead / 0 behind main, six changed paths. At final recheck, five of six exact-head workflows had completed successfully: Architecture, Decision Gateway, Marketplace BFF, Privacy Governance and Appearance. Container image builds remained in progress. No collector, authenticated delivery, retention, dashboards, alert routing or all-service coverage. | IN_PROGRESS | Platform reliability/security owners; approved private collector hostname, secret, network policy and on-call contacts | Complete exact-head CI, obtain independent privacy/security review, then prove authenticated staging span delivery and alert acknowledgement |

## Inventory and reconciliation snapshot

- GitHub API branch pagination: 385 branch refs across four pages (100 + 100 + 100 + 85); no fifth page returned.
- Pull requests: 360 total; 8 open and 352 closed (225 merged, 127 closed-unmerged).
- All 8 open PRs are preserved and individually compared to main or their declared parent. Their compare sets enumerate 227 unique commit SHAs with zero overlap; the current self-updating #388 register commit is the one intentional exclusion. #390 correctly remains based on #365.
- Full unique-commit reconciliation is not complete: 17/113 pending branch commit sets and 24/127 closed-unmerged PR commit sets were previously enumerated. The two newer branches for PRs #396 and #397 have exact commit sets enumerated and are incorporated into their named active PRs. The machine-readable branch register is refreshed on this PR branch; two new branch records (#396 and #397) and their 2/8 exact commit sets are preserved in active PRs.
- No branches deleted, no force pushes, no direct main commits, no PR merges.
- Current main SHA is b1616c75773b5478d8e79cd36a2bcc06c5054d16.
- No paid provisioning, production deployment/database mutation, live payment, GPU inference or external-provider mutation occurred.

## Accepted work and release decision

No production gate passed. No percentage of the fixed accepted remaining-work denominator is claimed. PR #397 is an in-progress instrumentation implementation with exact-head CI evidence, not deployed telemetry acceptance. REL-03/REL-09 code and contract checks likewise do not prove real runtime service connections or deletion. Keep checkout and Click It disabled; keep Twin/Try-On/Look It unavailable wherever provider, consent, licensing or masking requirements are unmet.


## Midday/ad-hoc engineering addendum — 2026-12-06 22:04 Africa/Nairobi

- REL-23 implementation change: the OTLP exporter now requires an explicit exact-host allowlist (`OTEL_EXPORTER_OTLP_ALLOWED_HOSTS`) and rejects wildcard, URL, port, duplicate and malformed entries. Startup fails closed if the configured HTTPS collector host is not allowlisted.
- Regression tests added for allowlist parsing, exact host matching, mismatch rejection and missing-allowlist startup failure. Existing endpoint, TLS, timeout, header-control and header-size tests remain.
- Code commits: `f93e8cea8051ce86001f897cc4f543720a50de51`, `ffb70487766252c35d2252311532a38b1ce3dfe6`, `be08b29889cef610fd283401231980c6b5f79aa9`. Configuration evidence commit: `7e2c4ef937c57f9fef67c877ec1ae850520490b2`.
- PR #397: [current reviewable change](https://github.com/cirvannaco-png/Cirvanna-demo/pull/397). Exact-head hosted CI is 5/6 successful at final recheck; Architecture, Decision Gateway, Marketplace BFF, Privacy Governance and Appearance passed, while container image builds remain in progress. No independent review is recorded.
- Release ledger REL-23 remains `in_progress`; no gate is passed. No real collector delivery, provider provisioning or deployment occurred.
- Required next: complete exact-head CI; request/obtain independent security review; only then qualify an approved private staging collector and prove authenticated span delivery and alert acknowledgement.


## REL-03 live provider execution addendum — 2026-12-06 22:04 EAT

A manual Neon snapshot was created and restored to a separate ready staging branch; the source branch was not replaced. All 11 databases were present, with 82 tables, 257 indexes, 301 constraints and 10 triggers. Exact row counts matched for all 82 tables. The restored branch had zero unvalidated constraints and zero unvalidated foreign keys. Commerce audit UPDATE and DELETE attempts by the actual runtime LOGIN were rejected by database triggers and rolled back. This is real staging restore evidence; it does not establish order/payment/inventory invariants because those business tables are empty. REL-03 remains in progress and no gate is passed.


**REL-03 additional test evidence:** On the isolated restored branch, a synthetic Catalog product/variant transaction and a Commerce merchant/listing/variant/order/item/reservation/inventory-movement/webhook/refund transaction each returned expected row counts inside a savepoint and zero rows after rollback. Four negative tests were rejected by PostgreSQL constraints/unique indexes (variant reservation bounds, order-item quantity, duplicate webhook event, duplicate order idempotency); audit UPDATE/DELETE were rejected by the immutability trigger. No fixtures remain. This verifies schema-level behavior only; it does not replace real deployed service/provider transactions or production data invariants.


## REL-10 execution addendum — 2026-12-06 22:50 Africa/Nairobi

- Implemented `.github/workflows/rel10-neon-staging-snapshot.yml`, `scripts/ops/create_neon_recovery_snapshot.sh` and `tests/ops/test_neon_recovery_snapshot.sh` on PR #396.
- Local checks: both shell files passed `bash -n`; fail-closed test proved no request is sent while policy approval is false; mocked API contract test verified a create POST followed by snapshot inventory GET and exact source-branch match; workflow YAML parsed.
- Exact-head hosted CI: Architecture validation and REL-10 staging recovery snapshot workflow both passed on `50dbcd2e614dcac4aee49c9cd794d046026a8ccb` (runs https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47693915834 and https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47693915870).
- Native Neon snapshot scheduling was attempted and rejected with HTTP 404, `backup schedule creation is not enabled for this project`. The GitHub Actions fallback remains dormant until explicit owner approval and retention are configured. No new REL-10 snapshot was created.
- Existing snapshot `snap-sweet-silence-bhx5udex` and restored branch `br-late-sun-bhwzoy9y` are REL-03 evidence only; not double-counted for REL-10.
- REL-10 remains BLOCKED: owner-approved daily frequency/retention, project-scoped `NEON_API_KEY`, RPO/RTO, named recovery owner/independent approver, private alert delivery and exact-candidate rollback remain unverified.


## Final reconciliation correction — 2026-12-06 22:50 Africa/Nairobi

- Current canonical main is `b1616c75773b5478d8e79cd36a2bcc06c5054d16`.
- All 8 open PR compare ranges were rechecked against current main (PR #390 against parent #365): #365 86/3, #388 116/1 (115 ahead through recorded parent; current self-update excluded), #389 34/1, #390 6/0, #394 1/1, #395 1/1, #396 8/1, #397 14/1. These ahead counts total 266 including the current #388 self-update commit; 265 are included in the register's parent snapshot.
- Open PR ledger: 265 exact SHAs enumerated with zero overlap, 2 additional #388 compare SHAs remain unenumerated but preserved in that active PR, and one current self-updating register commit is excluded. No unique work was discarded.
- PR #396 is mergeable but has no independent review; it remains open and unmerged. Its exact-head workflow's test job passed; staging snapshot execution was skipped pending owner approval.
