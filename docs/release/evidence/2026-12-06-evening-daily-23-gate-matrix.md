# Daily 23-gate execution matrix — 2026-12-06 evening

**Observed:** 2026-12-06 22:04 Africa/Nairobi  
**Canonical main:** `39cf322024b649ee370eadf064a5e6270a018332`  
**Fixed denominator:** 23 required gates  
**Mainline acceptance:** 0 passed / 23 blocked.  
**Working ledger:** 0 passed / 15 blocked / 8 in progress. REL-23 remains in progress; no gate passed. This is an activity ledger, not production acceptance.

| Gate | Concrete action and evidence assessed today | Status | Owner / dependency | Next action |
|---|---|---|---|---|
| REL-01 | Main exact-SHA Architecture workflow 46951237427 succeeded. PR #397 exact-head CI 7/7; PR #389 4/4. No strict source-lineage audit on a release candidate. | BLOCKED | Release engineer; exact candidate and strict lineage | Run all required workflows and strict lineage audit on one candidate SHA |
| REL-02 | Rechecked infrastructure prerequisites. Existing Neon staging is free-plan; no owner-approved backup policy/RPO/RTO/alert ownership or production workspace approval. | BLOCKED | Platform owner / budget approver | Approve canonical host, region, budget, recovery and alert owners |
| REL-03 | PR #389 head `b2d55053a5339e9f22dc58bafb0c08517990ca32` now passes 4/4 exact-head hosted workflows including container image build. No staging LOGINs, credentials, secret bindings or service connections created. | IN_PROGRESS | Database/reliability owner; independent security review and staging operator authorization | Obtain review, then execute guarded staging provisioning and negative cross-schema probes |
| REL-04 | Rechecked provider-issued OIDC lifecycle criteria; no new live issuer/login/refresh/logout/rotation evidence. | BLOCKED | Identity/security owner; approved OIDC provider | Execute provider-issued browser lifecycle and negative-token tests |
| REL-05 | No Stripe transaction or webhook test executed; test-mode-only restriction retained. | BLOCKED | Commerce/payment owner; Stripe test credentials | Execute idempotent test-mode payment, invalid/duplicate webhook and reconciliation suite |
| REL-06 | No new approved merchant/KYC/inventory source, freshness or oversell evidence. | BLOCKED | Marketplace operations owner | Verify real merchant and inventory provider lifecycle |
| REL-07 | CAL acceptance reviewed; no deployed current-main cross-surface SHOW/BLOCK/REVIEW journey or immutable purchase-receipt E2E. | BLOCKED | Decision-platform owner; deployed service identities | Run current-main CAL route and receipt immutability E2E |
| REL-08 | Rechecked #394 research boundary; dossier is not a licensed safety/FCI provider execution or independent validation report. | IN_PROGRESS | Model validation owner; provider licence, corpus, independent assessor | Run pinned provider on approved corpus with calibration/subgroup/failure report |
| REL-09 | PR #389 exact-head provisioning/Privacy Governance CI 4/4; #395 compatibility CI 3/3. These are code checks. Appearance deletion workflow still requires protected provider URL/token; no deletion executed. | IN_PROGRESS | Security/privacy owner; independent review and provider secrets | Complete independent review and real consent/deletion/revocation propagation |
| REL-10 | PR #396 now includes a fresh 2026-12-06 read-only Neon recheck: free_v3, 6-hour PITR, two branches, zero snapshots, empty default-branch schedule, unprotected default branch and public connections not blocked. No new snapshot, restore or rollback performed. | BLOCKED | Database/reliability owner; policy approval and independent approver | Obtain staging-only snapshot frequency/retention and RPO/RTO decision; then exercise isolated restore |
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
- Current main SHA remains `39cf322024b649ee370eadf064a5e6270a018332`.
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
