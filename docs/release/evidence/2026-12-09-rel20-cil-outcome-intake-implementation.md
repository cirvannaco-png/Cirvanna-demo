# REL-20 implementation promotion — 2026-12-09

**Gate:** REL-20 — CIL recommendation-outcome event adapter  
**Status:** IN_PROGRESS; not passed  
**Inspected main commit:** `736bca1e5a6e74e85e19415d8d99f3f4d1bf2d70`

## Existing implementation verified on main

- `services/intelligence-service/app/main.py` defines the durable `cil_recommendation_outcomes` record and internal `POST /outcomes` intake.
- The endpoint verifies HMAC-signed consent receipts scoped to `recommendation_outcome_learning` and signed CAL receipts scoped to the exact product, candidate and context with verdict SHOW.
- Consent subject pseudonym must match the keyed contributor token.
- Event IDs are idempotent; exact replays return the stored event, while changed-payload reuse is rejected.
- The aggregation and learning-signal paths suppress cohorts below 30 distinct contributors.
- A qualifying unsuitable-share signal creates a CAL review request; a CAL-authorized reviewer records the final SHOW/BLOCK decision. The service does not automatically suppress products from an aggregate.

## Existing regression coverage

`services/intelligence-service/tests/test_service.py` includes signed-consent/CAL receipt intake, event replay/conflict, a 30-distinct-contributor aggregation, CAL review-queue creation, and final CAL decision coverage.

These are repository test contracts; this session did not execute a fresh provider-backed staging run of the Intelligence Service.

## Remaining acceptance blockers

The missing piece is the first-party trusted adapter from the authenticated Wardrobe/PNELLY feedback flow into CIL. The existing BFF feedback route writes to Wardrobe/Identity Learning/TAL and is not treated as a CIL suitability feed. Identity Learning consent issuance and keyed contributor pseudonym retrieval must be bound to the verified Commerce subject; CAL must supply the exact signed SHOW receipt; only explicit customer suitability reports may be submitted. Consent revocation, expiry, replay, real service identities, durable staging persistence and CIL-to-CAL retrieval must then be proven end-to-end.

No click, save, purchase or Complementer reaction is reclassified as a suitability outcome. REL-20 remains IN_PROGRESS, not passed.
