# ADR-0003: CRFP marketplace and system-wide scopes

- **Status:** Accepted naming and scope decision; detailed runtime contracts remain open
- **Date:** 2026-11-08
- **Supersedes:** ADR-0002's incorrect separation of CRFP and CFRP

## Context

The product owner clarified that **CFRP was a typo**. The canonical acronym is **CRFP**. There are two CRFP scopes: one belongs to marketplace workflows; the other applies throughout Cirvanna. They share a name but are not interchangeable implementations.

## Decision

1. Use **CRFP** as the only canonical spelling in current architecture, code, contracts, documentation, and telemetry.
2. Treat **Marketplace CRFP** and **System-wide CRFP** as separate scopes with separately documented responsibilities, contracts, tests, and ownership.
3. System-wide CRFP defines shared semantics for Cirvanna. Marketplace CRFP defines marketplace-specific requirements and integrates with shared system-wide contracts where applicable.
4. Do not collapse the two scopes into one generic implementation, and do not create a competing system-wide authority from marketplace-specific behavior.
5. Retain historical archive filenames and hashes when changing them would damage provenance. A historical CFRP filename is a known typo, not a separate capability.
6. Do not infer detailed CRFP semantics from the acronym or a historical source label. Runtime promotion requires the authoritative specification for each scope, typed/versioned contracts, explicit authority and failure semantics, tests, privacy/security review, and integration evidence.
7. FCI continues to own fit-confidence estimation and calibration. CAL remains the sole final `SHOW` / `BLOCK` / `REVIEW` display arbiter under ADR-0001 unless a separately reviewed ADR explicitly changes that architecture.

## Scope boundaries

| Dimension | System-wide CRFP | Marketplace CRFP |
| --- | --- | --- |
| Reach | Across Cirvanna domains and system components | Marketplace workflows and shopper/merchant integration |
| Primary responsibility | Reusable system-level CRFP semantics and capability | Marketplace-specific CRFP requirements, workflows and integration |
| Consumers | Approved cross-system services and product surfaces | Marketplace BFF, Commerce and marketplace decision flows where specified |
| Contract | System-wide versioned contract with explicit compatibility policy | Marketplace-scoped contract compatible with shared semantics |
| Data ownership | System-level domain data with explicit user/tenant boundaries | Marketplace-owned data only where explicitly required |
| Authorization | Shared identity, service-to-service authorization and applicable consent rules | Marketplace roles, customer/merchant boundaries and applicable consent rules |
| Failure behavior | Typed unavailable/unknown behavior; no bypass of consumer policy gates | Marketplace-safe degradation; no bypass of hard constraints or CAL |
| Release gate | Cross-system contract, compatibility and consumer integration evidence | Marketplace contract and end-to-end storefront evidence |
| Prohibited shortcut | Must not absorb marketplace-only assumptions or storefront persistence | Must not fork or silently redefine shared system-wide rules or authority |

The table establishes scope boundaries, not unverified business rules. Exact inputs, outputs, algorithms, data ownership, and authority semantics remain specification work.

## Legacy candidate handling

The preserved candidate bundle describes per-user signal reinforcement, confidence updates/decay, advisory adjustments and a process-local actor queue. Its persistence adapters are simulated or incomplete; it does not establish durable distributed state, cross-process consistency or a validated acceptance contract. This describes the archived candidate only and does not assign it to either CRFP scope.

Retain the source archive and hashes for provenance. Do not import the candidate into either scope until a reviewed dossier maps its behavior to the correct scope and demonstrates compatibility, data rights, security and operational suitability.

## Required scope contracts

Before runtime integration, document and test each scope independently:

1. Source owner, authoritative specification, version, license, complete source bundle, hashes and modifications.
2. Scope-specific responsibilities, explicit non-responsibilities and overlap analysis against FCI, USI, NPL, TAL, EEPL, CAL, Marketplace BFF, Catalog and Commerce.
3. Versioned typed requests/responses, identifiers, units, null/unknown states, errors, reason codes and compatibility policy.
4. State ownership, tenant/user isolation, consent, retention, deletion, replay, idempotency, concurrency and migration semantics.
5. Scoring/assessment equations and evidence semantics where applicable, including uncertainty and calibration claims.
6. Explicit advisory/binding authority. Neither scope may create a second display arbiter or weaken hard constraints.
7. Trust boundaries, subject verification, candidate/product binding, source freshness, signing, authorization and failure behavior.
8. Unit, property, contract, integration, adversarial, replay and cross-scope isolation tests.
9. Operational evidence and rollback plan for any deployable implementation.

## Consequences

- The source registry and migration inventory represent one CRFP concept with two scope entries.
- Historical source artifacts remain intact for lineage; no runtime implementation is promoted by this correction.
- Production readiness remains blocked until each scope's authoritative specification, contract, implementation and integration evidence are verified.
