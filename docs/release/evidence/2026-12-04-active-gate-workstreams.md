# Active release-gate workstreams — 2026-12-04

**Canonical main:** `39cf322024b649ee370eadf064a5e6270a018332`  
**Fixed denominator:** 23 required gates  
**Current acceptance count:** 0 passed, 7 in progress, 16 blocked.  
**Release decision:** BLOCKED. Moving a gate to `in_progress` records active engineering; it does not mean its acceptance criteria are met.

## Workstreams moved to in progress

| Gate | Active work | Current evidence | Remaining acceptance blockers |
|---|---|---|---|
| REL-03 — Managed database migrations and restore | [PR #389](https://github.com/cirvannaco-png/Cirvanna-demo/pull/389), head `14d4f920276715649e00a71094f0a41c7cddf010` | Guarded staging LOGIN provisioning, exact project/host/TLS guard, GSS encryption disabled, 10/10 local target-guard tests; Architecture and PostgreSQL contract CI passed | Independent security approval; explicit staging-operator authorization; provision three dedicated LOGINs through approved secret manager; positive/negative service isolation; deployed connections; isolated restore and immutable CAL audit verification |
| REL-09 — Security, privacy, consent and deletion | [PR #389](https://github.com/cirvannaco-png/Cirvanna-demo/pull/389), plus current-main scheduled workflow evidence | Least-privilege provisioning guard and privacy contract work | Missing Actions secrets for appearance deletion and CIL retention; live consent revocation/purge/deletion propagation; independent security/privacy review and deployed verification |
| REL-08 — Safety and calibrated FCI providers | [PR #394](https://github.com/cirvannaco-png/Cirvanna-demo/pull/394), head `56d9950e817b3a3a25483db693de29c3f7bd5a5e` | Model mechanism-transfer dossier; 2/2 exact-head workflows passed | Real independently validated safety/FCI providers, representative corpora, pinned hashes, calibration/subgroup reports, drift and provider-failure tests |
| REL-14 — Click It privacy, rights and child safeguards | [PR #365](https://github.com/cirvannaco-png/Cirvanna-demo/pull/365), head `f7630bb8c23c82699cef0052561802fed95047c6` | 24/24 exact-head workflows passed; route-containment and visual qualification work | Licensed pinned masking provider, rights-cleared dataset, subgroup false-negative evaluation, real staging route inventory, deletion/cache/CDN proof and independent assessor; Click It remains disabled |
| REL-17 — Persistent Twin identity and validated representation | [PR #365](https://github.com/cirvannaco-png/Cirvanna-demo/pull/365) | Twin generation and geometry contract workflows passed | Licensed full-body reconstruction, calibrated geometry/measurement validation, persistent registry/asset integration, consent/deletion/restore and qualified GPU runtime |
| REL-18 — PNELLY Look It consent-bound image search | [PR #365](https://github.com/cirvannaco-png/Cirvanna-demo/pull/365) | Look It training-data, Marketplace BFF and PNELLY route-contract checks passed | Real provider-backed retrieval, rights-cleared independent held-out evaluation, consent/revocation/deletion proof and CAL-gated output acceptance |
| REL-21 — PNELLY conversational discovery and wardrobe loop | [PR #365](https://github.com/cirvannaco-png/Cirvanna-demo/pull/365) | PNELLY route and wardrobe integration contract checks passed | Deployed authenticated end-to-end loop, persistent rotation state, live CAL/CIL evidence, subject isolation and deletion/export verification |

## Exact current-main workflow blockers

The latest current-main scheduled workflows fail closed because the following repository Actions secrets are absent:

- `APPEARANCE_SERVICE_URL`
- `APPEARANCE_SERVICE_TOKEN`
- `CATACACI_CIL_RETENTION_URL`
- `CATACACI_CIL_RETENTION_TOKEN`

The failed workflows stop before invoking deletion/retention providers. Do not disable the checks or replace them with no-op success. Configure approved private HTTPS endpoints and credentials through GitHub repository Settings → Secrets and variables → Actions; never paste tokens into chat or Git.

## Safety and approval boundary

No production deployment, paid provisioning, database DDL/DML, staging LOGIN creation, secret binding, live payment, Click It enablement or destructive branch operation was performed. PR #365 remains a draft and is two commits behind main; PR #389 has no independent APPROVED security review; PR #394 is research only. All seven workstreams remain subject to their full acceptance criteria.

## Additional Privacy Governance CI blocker and focused correction

After the GSS/TLS guard commit, PR #389's exact-head Privacy Governance workflow failed 40/50 tests. The full traceback isolated a dependency API incompatibility: FastAPI 0.165.1 called OpenTelemetry API 1.46.0's `get_logger` with positional parameters that had become keyword-only.

A focused correction is now isolated in [PR #395](https://github.com/cirvannaco-png/Cirvanna-demo/pull/395), head `96e38afbf0319fc5449a14a5028a72d822bbd40e`, constraining `opentelemetry-api>=1.44,<1.46`. With version 1.45.3, the full Privacy Governance suite passed **50/50** locally. Hosted Architecture and Privacy Governance workflows passed; the container image build remains pending. PR #395 is not merged and still requires independent review.

This dependency correction is necessary to restore deterministic CI; it does not prove production privacy providers, consent revocation, deletion propagation or deployment. REL-09 remains in progress, not passed.
