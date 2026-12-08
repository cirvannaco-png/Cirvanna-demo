# Three-gate implementation promotion — 2026-12-08

**Classification:** implementation promotion only; not a production release approval.
**Canonical main at promotion start:** a89e0acf66a45a07b616fdf404d72e3c230c8116 (after PR #450).
**Scope:** REL-07, REL-08 and REL-12. No other gate is changed by this promotion batch.

## REL-07 — CAL display gate and durable decision receipts

PR #450 was merged to main as a89e0acf66a45a07b616fdf404d72e3c230c8116.

The merged change closes two fail-open cases in the Decision Gateway and Decision Service:
- Missing candidate/context-scoped CIL review evidence now fails closed rather than being interpreted as neutral.
- Either production environment marker is sufficient to require CIL review; a conflicting development marker cannot downgrade enforcement.
- The Decision Service does not persist a decision receipt when the required review is missing.

Exact PR-head checks for 73130a0b310e72e480bb5ef52f076e3cfe786af4 passed: Decision API, Decision tests, Architecture, release-gate contracts, Privacy Governance, Virtual Try-On and container image builds (7/7).

**Remaining acceptance:** post-merge main checks must finish successfully; independent security review; deployed CIL/CAL provider E2E across Gateway and Decision Service; all-surface SHOW/BLOCK/REVIEW and stale/malformed/mismatch/revocation cases; fresh purchase-action receipts and Commerce runtime immutability proof. No REL-07 pass is claimed.

## REL-08 — Independent safety and calibrated FCI providers

Current-main code includes:
- Candidate-bound signed safety and FCI provider adapters in the API Gateway.
- Validation manifests with evaluator identity, scope, model version, report digest, signature and validity window.
- Fail-closed rejection of invalid candidate snapshots, expired validation manifests and untrusted evidence.
- Typed FCI evidence-coverage contracts and offline calibration metrics.
- A predictive release validator requiring model/dataset SHA-256 digests, subject-disjoint evaluation, predictions after the training cutoff, outcomes observed after prediction, sample/subject thresholds, declared market/category slices, Brier score, ECE, ROC AUC and high-confidence failure analysis.

The existing contract tests are code-level tests only. Their provider responses and validation manifests are fixtures, not real independent provider evidence.

**Remaining acceptance:** select licensed providers; obtain real consented and representative evaluation corpora; run independent safety and fit validation; pin actual model/report digests; publish signed independent reports with sample counts, subgroup/calibration/uncertainty metrics, drift policy and provider failure results; verify deployed service identities and provider operations. No mocked PASS is counted as provider acceptance. No REL-08 pass is claimed.

## REL-12 — Capability claims and launch scope

The launch-claim register below deliberately distinguishes implemented foundations from capabilities that are not validated or deployed.

| Capability | Launch label | Evidence-based boundary |
|---|---|---|
| FCI | limited | Typed estimate, evidence coverage and offline predictive validator exist; no trained, empirically calibrated production predictor is certified. |
| Safety evidence | limited | Signed provider adapter contract exists; no licensed, independently validated live provider/report is accepted. |
| NPL / USI | limited | Preference and consent-aware service paths exist; full deployed identity/provider lifecycle and production operations are not accepted. |
| CAL | limited | Sole-authority decision path and durable receipt foundations exist; provider-backed cross-surface and purchase-action acceptance remains incomplete. |
| DermalSight | unavailable | Preview foundations only; no validated skin analysis or diagnostic capability is released. |
| Virtual Twin | limited | Consent, registry and private-asset foundations exist; full-body representation and persistent renderer are not independently validated. |
| Virtual Try-On | unavailable | Contracts and orchestration foundations exist; licensed model/parser and validated GPU inference are not release-qualified. |
| PNELLY | limited | Conversational discovery and wardrobe integration exist; full deployed journey and calibrated outcome loop are not accepted. |
| Complementer | limited | Advisory-only role; it cannot authorize products, alter hard constraints or replace CAL. |
| Click It | unavailable | Remains disabled pending masking, rights, child-safety, route-containment and independent assessment. |
| Look It | limited | Consent-bound route foundations exist; provider-backed staging and full release evidence remain outstanding. |
| Multi-market checkout | limited | Core comparison/checkout contracts exist; trusted live FX, tax, fulfilment and provider reconciliation are not accepted. |
| Brand/distributor portals | limited | Portal foundations exist; independently scoped real tenants, durable operational metrics and end-to-end tenant isolation are not accepted. |
| CIL recommendation outcomes | unavailable | CIL ingestion and receipt-verification contract exists; first-party trusted customer adapter is not connected. |
| Canonical production deployment | unavailable | No complete canonical production service graph, verified recovery and rollback evidence exists. |
| Production telemetry/on-call | limited | Selected service instrumentation exists; centralized alerting, on-call and incident operations are not accepted. |

No accuracy, fit prediction, skin diagnosis, full-body reconstruction, masking, live payment, fulfilment, provider or production-readiness claim may be inferred from these labels.

**Remaining acceptance:** product owner/risk approver must explicitly approve the launch scope and the labels above (or supply corrections). This evidence is a proposed scope register, not a fabricated signature. REL-12 is promoted to IN_PROGRESS pending that approval and a final claim audit against the exact launch build.

## Promotion decision

REL-07, REL-08 and REL-12 move from BLOCKED to IN_PROGRESS based on merged/verified implementation foundations and explicit remaining acceptance work. This is not a reduction of their acceptance criteria. None is marked PASSED; none authorizes production release.

The exact main commit for the next ledger refresh must be recorded after this PR merges and its post-merge CI completes.
