# 2026-12-17 implementation promotion snapshot — REL-11, REL-17, REL-18, REL-19

Observation baseline: `main` at `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.
This record supports promotion from `blocked` to `in_progress` only. It is not production acceptance, staging certification, an independent security review, or permission to deploy or mutate production.

## REL-11 — deployed staging end-to-end evidence

- PR [#466](https://github.com/cirvannaco-png/Cirvanna-demo/pull/466), head `e4caa78291019401581d9ffc23ceecab85cddada`.
- Exact-head workflow runs: staging probe contract `49151829715` and Architecture validation `49151829732`; both succeeded.
- Promotion basis: a real black-box staging preflight implementation is under development.
- Still outstanding: an actual deployed staging journey covering identity, consent, discovery, hard constraints, CAL, checkout, webhook reconciliation, persistence, failure paths and audit on the exact candidate.

## REL-17 — persistent Twin identity, consent, assets and validated representation

- PR [#462](https://github.com/cirvannaco-png/Cirvanna-demo/pull/462), head `0afc5ac1c06ae45461ac3c9942b0aedc4dc51362`: serialized Twin deletion outbox workers.
- PR [#463](https://github.com/cirvannaco-png/Cirvanna-demo/pull/463), head `e632ef2e266b673aab9da4b96d2d37197c4921d7`: Asset Service database privilege isolation.
- Exact-head workflows for both PRs succeeded: Twin Registry, Privacy Governance, Architecture, service LOGIN provisioning contracts, private asset/VTON and container image checks as applicable.
- Still outstanding: actual dedicated non-owner runtime LOGIN principals, deployed service connections, managed DB and private object-store integration, consent-bound lifecycle, licensed full-body model, independently reviewed validation attestation, and end-to-end restore/deletion drills.

## REL-18 — PNELLY Look It consent-bound image search

- PR [#467](https://github.com/cirvannaco-png/Cirvanna-demo/pull/467), head `4e0620ed80fb7d55177b9ec65099812047a3c75c`.
- Six exact-head workflows succeeded: Privacy Governance, Twin/Vision/Catalog/PNELLY contracts, Vision contracts, PNELLY route contracts, Architecture and container builds.
- Promotion basis: exact consent version and expiry enforcement is being implemented.
- Still outstanding: verified same-origin BFF subject binding, canonical Identity Consent integration, independent PNELLY consent re-verification, post-processing revocation, real staging E2E, external-provider privacy approval where applicable, and CAL-gated result release. Click It remains separately disabled.

## REL-19 — brand and distributor tenant portals and dashboards

- PR [#476](https://github.com/cirvannaco-png/Cirvanna-demo/pull/476), head `5912b4df37be076f9f9d0d939074494bd8535b2f`.
- Four exact-head workflows succeeded: Privacy Governance, Architecture, Commerce and container image builds.
- Promotion basis: typed business organizations, memberships, brand/distributor account foundations, scoped authorization and audit groundwork.
- Still outstanding: legal-entity verification, invitation acceptance, complete role APIs, isolated dashboards, durable commerce-event metrics, nested-resource tenant predicates, managed PostgreSQL staging migration/restore, and independent security review.

## Review and release boundary

No independent PR review was recorded for these four workstreams at observation time. CI success is implementation evidence only. None of these gates is marked passed and no production deployment, paid provisioning, production database mutation, live payment, or provider-side destructive operation was performed.
