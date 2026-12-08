# REL-07 CIL feedback-review hardening — 2026-12-08

## Ownership and release state

- Schedule owner: authentication/identity and server-authoritative authorization workstream.
- Exclusive gate: REL-07 — CAL display gate and durable decision receipts.
- Registry owner role: Decision-platform owner.
- Gate state: **BLOCKED**. This session does not claim acceptance or promotion to VERIFIED IN STAGING / RELEASED.
- Canonical main at session start: `81d3de713145b91096ee05d0247a075c879f6723`.
- Focused branch: `fix/rel07-fail-closed-missing-cil-cal-review-2026-12-08`.
- PR: [#450](https://github.com/cirvannaco-png/Cirvanna-demo/pull/450).
- Code head verified by the listed exact-head workflows: `43a7610173874c68be62f83cd0befe55bb8f10db`.

## Concrete production defects

1. The Decision Gateway accepted an empty CIL feedback-decision response as an empty map. A candidate without a context-scoped human review could therefore continue through the ordinary CAL result.
2. The Decision Service returned `None` when no candidate/context review matched. Under required enforcement, this treated missing authorization evidence as neutral.
3. Both services selected `CIRVANNA_ENVIRONMENT` ahead of `COMMERCE_ENVIRONMENT`. A development marker could mask a production marker and disable mandatory review enforcement when the explicit flag was false.

## Implementation on PR #450

- The Gateway now returns HTTP 503 when any requested candidate lacks exactly one matching context-scoped review.
- The Decision Service now returns HTTP 503 when its required candidate/context review is absent.
- The Decision Service regression verifies that no durable decision receipt is persisted after this failure.
- Both services treat either production environment marker as sufficient to make review enforcement mandatory; a conflicting development marker cannot downgrade it.
- Development remains optional only when neither environment marker identifies production and enforcement is explicitly disabled.

## Exact-head hosted verification

Exact tested code head: `43a7610173874c68be62f83cd0befe55bb8f10db`.

| Workflow | Run | Result |
|---|---:|---|
| Decision Service checks | [48140735554](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140735554) | PASS |
| Decision Gateway checks | [48140735291](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140735291) | PASS |
| Architecture validation | [48140735253](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140735253) | PASS |
| Release-gate contract tests | [48140734995](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140734995) | PASS |
| Privacy Governance checks | [48140735448](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140735448) | PASS |
| Container image builds | [48140735276](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48140735276) | IN PROGRESS at evidence capture |

- Hosted Decision Service, Gateway, release-gate contract, architecture and Privacy Governance jobs passed on the exact code head.
- The container image matrix had not completed at evidence capture.
- No local test run is claimed.
- No independent review was recorded. The automated Codex review could not complete because the review usage limit was reached.

## Provider and database evidence — read-only

Neon staging project `cirvanna-catalog-staging` (`twilight-leaf-50209271`), AWS eu-central-1, PostgreSQL 17, plan Free:

- On default branch `br-empty-unit-bhpa7igy`, Commerce database `cirvanna_commerce` contains `public.commerce_cal_purchase_audits`.
- The table is owned by `cirvanna_commerce_schema_owner`, not `cirvanna_commerce_runtime`.
- PostgreSQL catalog inspection confirmed enabled UPDATE/DELETE and TRUNCATE rejection triggers, both invoking `commerce_cal_purchase_audits_reject_mutation()`.
- The trigger function raises SQLSTATE `55000`.
- The runtime role is not table owner, is not superuser, has no TRUNCATE privilege, and has no role-creation or replication capability. It has UPDATE/DELETE table privileges, but the enabled database triggers reject those mutations; the runtime cannot disable or drop owner-controlled triggers.
- The same two enabled triggers were confirmed on isolated restore branch `br-late-sun-bhwzoy9y`.
- Prior REL-03 evidence records controlled UPDATE/DELETE/TRUNCATE rejection tests on the isolated restore, with SQLSTATE `55000` and post-test row/fingerprint parity.

No database rows were mutated. No migrations, role grants, credentials, deployment, payment or provider configuration were changed.

## Repository and cross-schedule reconciliation snapshot

- Live main SHA: `81d3de713145b91096ee05d0247a075c879f6723`; GitHub branch metadata and compare-to-main both confirmed this head.
- Remote branches: **440**, fully enumerated over six pages with no duplicate branch names. The new REL-07 branch is included.
- Pull requests: **413** across five API pages — 6 open, 407 closed, 266 merged, 141 closed-unmerged.
- The committed branch register still records 429 branches and 402 PRs, and its recorded main SHA is nine commits behind current main. Its previous 177 pending branch dispositions remain unresolved; the 11 newly observed branches still need commit-level disposition.
- Open PRs preserved: #450 (this schedule), #403, #394, #390, #388 and #365. No other schedule's PR or branch was modified.
- PR #450 has four focused files, eight commits ahead of main and zero behind at the time of the comparison. It is not merged.
- Main reports `protected=false`; the rulesets endpoint returned zero rulesets. No protection setting was changed.

## Fixed 23-gate ledger

Current machine-readable ledger: 1 passed, 9 in progress, 13 blocked.

- REL-04 remains IN PROGRESS; merged session-revocation hardening does not replace real provider-issued browser lifecycle evidence.
- REL-09 and REL-14 remain IN PROGRESS; their merged deletion/purge improvements do not constitute full privacy acceptance.
- REL-07 remains BLOCKED pending real provider-backed cross-surface evidence, purchase-action receipt verification, immutable audit/runtime-role acceptance and independent security review.
- No second gate was claimed or modified. The exclusive schedule boundary prohibits taking Gate 10 or the evening privacy/deletion workstream.
- Accepted release-gate movement this session: **0/23**. Code implementation and CI are not gate acceptance; no completion percentage is claimed.

## Blockers and next action

1. Complete the exact-head container image matrix.
2. Obtain an independent security review. The automated review service is unavailable at its current usage limit, and the repository currently has no effective main ruleset.
3. Run real CIL/CAL provider-backed staging E2E for empty, malformed, stale, mismatched, BLOCK and SHOW decisions across Gateway and Decision Service, without weakening ordinary CAL gates.
4. Reconcile the current branch/PR inventory and preserve all unresolved unique commits.

**Next implementation target:** finish REL-07's real provider-backed CIL review lifecycle verification on an isolated zero-cost staging deployment, after exact-head CI and independent review are complete.
