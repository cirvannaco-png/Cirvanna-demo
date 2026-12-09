# REL-21 implementation promotion — 2026-12-09

**Gate:** REL-21 — PNELLY conversational discovery and integrated wardrobe loop  
**Status:** IN_PROGRESS; not passed  
**Inspected main commit:** `736bca1e5a6e74e85e19415d8d99f3f4d1bf2d70`

## Existing implementation verified on main

- `services/marketplace-bff/app/main.py` resolves the active shopper through Commerce `GET /me`; request-body subject IDs are not trusted.
- The daily-looks route reads only active wardrobe items owned by the verified subject and rejects cross-subject/schema mismatches.
- Rotation state is read from the Wardrobe service under the verified subject, validated against active item IDs, and updated through versioned writes.
- The BFF uses a bounded compare-and-swap retry: on a concurrent 409 it reloads state and recomposes rather than merging stale exposure sets; a transport retry reuses the same request ID/payload.
- BLOCK/REVIEW eligibility paths return no looks and do not advance rotation.
- The learning export path includes subject-scoped wardrobe feedback, rotation state and wear history.
- The deletion path removes rotation state and wear history and reports partial deletion rather than claiming success when a sub-operation fails.
- Complementer feedback is separately authenticated and recorded as minimal, consented TAL observation; Complementer remains advisory-only.

## Existing regression coverage

`services/marketplace-bff/tests/test_main.py` covers daily-look subject binding, active wardrobe filtering, user-declared context, rotation-state persistence, and learning export scope. The same file includes negative cross-subject and deletion-path tests.

These are repository test contracts; this session did not run a real deployed staging user journey.

## Remaining acceptance blockers

REL-21 still depends on the missing first-party, receipt-bound CIL suitability adapter described in REL-20. The complete bounded conversation reset/export/deletion lifecycle, real authenticated service identities, exact-main staging verification, and CAL/CIL rights/evidence approval across the full discovery/wardrobe journey remain to be independently demonstrated.

No production readiness or end-to-end acceptance is claimed.
