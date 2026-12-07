# REL-06 marketplace test coverage and provider blockers

Date: 2026-12-07  
Base inspected: `04ff87c2782f4831e4029fc419f09f0d99d85a42`  
Scope: evidence inventory and promotion to in progress; not production certification.

## Existing implementation and automated coverage on the inspected main

The Commerce service models merchant applications, legal entity fields, operating markets, merchant decisions, owner-scoped listings and inventory. The current tests in `services/commerce-service/tests/test_commerce.py` include:

- `test_merchant_application_is_persisted_and_approval_requires_verification`: application persistence, duplicate application rejection, applicant self-assertion rejection, and admin decision audit.
- `test_production_merchant_approval_fails_closed_without_provider_verification`: with provider verification required, missing/untrusted adapter configuration prevents approval and leaves the merchant pending.
- `test_market_activation_rechecks_merchant_verification_for_new_market`: failed/stale provider evidence prevents activation of a new operating market.
- `test_inventory_adjustment_is_owner_scoped_and_cannot_cross_reserved_floor`: merchant ownership enforcement and reserved-stock floor.
- Merchant directory and listing tests exercise admin authorization and owner scoping.
- Inventory audit exposes negative stock/reservation invariant violations to authorized administrators.

The merchant verification adapter is deliberately fail-closed when provider verification is required. The repository's provider integration guide explicitly says that no merchant KYC or fulfilment vendor is selected by the current repository and requires a product/commercial owner decision per operating market.

## Acceptance still outstanding

The current test fixtures and deterministic adapter stubs are not real KYB/KYC evidence and must not be represented as such. REL-06 requires:

1. An approved verification provider for the Kenya operating market (and any additional market enabled), including legal entity, data-processing, coverage, sandbox and escalation review.
2. A real provider-issued verification result bound to the exact merchant/legal entity and market, with current status, provider reference, observed/expiry time and authenticated event/readback.
3. A named human admin decision and audit record; rejected, expired, mismatched-subject and provider-timeout cases remain inactive.
4. A small, owner-approved merchant cohort and reviewed real catalog products, variants, offers and inventory snapshots with source freshness.
5. Staging concurrency evidence that simultaneous checkouts cannot oversell, plus suspended/unavailable-stock suppression and cross-merchant isolation.
6. Exact candidate SHA and independently reviewed marketplace-operations evidence.

No real merchant KYC result, merchant cohort approval, or third-party provider certification is asserted by this record. No merchant was activated and no production inventory was changed.

## Promotion decision

Promote REL-06 from `blocked` to `in_progress` because the application, human-decision workflow, provider-verification enforcement and owner-scoped inventory controls have existing implementation and deterministic regression coverage. Do not set `verified_commit`; do not mark the gate passed. Provider selection, real verification, approved cohort, reviewed inventory and concurrency acceptance remain open.
