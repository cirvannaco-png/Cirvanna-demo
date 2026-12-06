# REL-03 live staging snapshot and restore verification — 2026-12-06

**Observed:** 2026-12-06 22:04 Africa/Nairobi  
**Canonical main at observation:** `39cf322024b649ee370eadf064a5e6270a018332`  
**Gate:** REL-03 — Managed database migrations and restore  
**Environment:** staging only; no production database touched

## Provider operation

Neon project `cirvanna-catalog-staging` (`twilight-leaf-50209271`), AWS Frankfurt `eu-central-1`, PostgreSQL 17.

- Source/default branch: `main` (`br-empty-unit-bhpa7igy`).
- Manual snapshot created: `snap-sweet-silence-bhx5udex`, name `cirvanna-rel03-evening-recovery-2026-12-06`.
- Snapshot created: `2026-12-06T19:04:28Z`; expires: `2026-12-13T19:00:00Z`.
- Restored branch: `cirvanna-rel03-restore-2026-12-06` (`br-late-sun-bhwzoy9y`), restore status `restored`, ready at `2026-12-06T19:04:33Z`.
- Restore used `finalize=false`; the source/default branch was not replaced.
- No schema migration, source-branch DDL/DML, default-branch change, production deployment, paid plan upgrade or production operation occurred.

## Structural and row-count verification

All 11 databases were present on the source and restored branch. Exact row counts for all **82 application tables** matched between source and restore. Aggregate structural counts also matched:

| Database | Tables | Indexes | Constraints | Triggers |
|---|---:|---:|---:|---:|
| `cirvanna_catalog` | 4 | 15 | 9 | 0 |
| `cirvanna_commerce` | 30 | 120 | 120 | 2 |
| `cirvanna_decision_receipts` | 8 | 16 | 32 | 4 |
| `cirvanna_decision_audit` | 8 | 16 | 32 | 4 |
| `cirvanna_asset` | 1 | 6 | 10 | 0 |
| `cirvanna_npl` | 4 | 10 | 14 | 0 |
| `cirvanna_cil` | 8 | 21 | 10 | 0 |
| `cirvanna_cultural_identity` | 3 | 7 | 9 | 0 |
| `cirvanna_wardrobe` | 8 | 21 | 40 | 0 |
| `cirvanna_privacy_governance` | 4 | 12 | 8 | 0 |
| `cirvanna_appearance` | 4 | 13 | 17 | 0 |
| **Total** | **82** | **257** | **301** | **10** |

On the restored branch, all 301 constraints are validated; all 46 foreign keys are validated. No unvalidated constraint or foreign key was found.

The 82 tables contained four existing rows in total: one Commerce CAL audit, one VSL profile in Decision Receipts, and one Decision Receipt plus one VSL profile in Decision Audit. Catalog products, Commerce orders, order items, inventory movements, payment webhook events and refund attempts had zero rows. Therefore row-count parity is proven, but real order/payment/inventory business invariants cannot be established from this empty staging dataset.

## Migration versions

The following live PostgreSQL migration revisions matched between source and restored branch:

- Catalog: `20261104_0002`
- Commerce: `20261121_0016`
- CIL: `20261120_0006`

The separate Supabase staging project `cirvanna-staging` (`opmfudcofezmatqqsfho`), Frankfurt, PostgreSQL 17.12, reported 23 applied migrations through `20261125170001` (`bff_0001_auth_private_sessions`). This includes the Identity Learning migration chain through `identity_0017_private_service_rls`.

Its private application schemas contain 16 tables: 12 in `identity_private`, 2 in `twin_private`, and 2 in `auth_private`. All 16 have RLS enabled and 16 matching policies exist. FORCE RLS is enabled on 0/16. Six application/service group roles were observed and all are NOLOGIN: `cirvanna_bff_auth`, `cirvanna_bff_auth_app`, `identity_learning_app`, `identity_learning_service`, `twin_registry_app`, and `twin_registry_service`. No dedicated service LOGIN principal or deployed application connection was verified.

## Commerce CAL audit immutability on restored branch

The restored `commerce_cal_purchase_audits` table is owned by `cirvanna_commerce_schema_owner`, not `cirvanna_commerce_runtime`.

The actual `cirvanna_commerce_runtime` LOGIN connection succeeded. It is not a superuser, database creator, role creator, replication role or RLS bypass role, and it is not a member of the audit table owner role. It has no TRUNCATE privilege on the audit table. UPDATE and DELETE privileges are present at the table ACL level, but the two database triggers enforce immutability.

On the isolated restored branch, a transaction inserted a uniquely identified sentinel audit row and attempted UPDATE. PostgreSQL rejected the mutation with SQLSTATE `55000` and `commerce_cal_purchase_audits is immutable`; the transaction rolled back and a follow-up query confirmed zero sentinel rows remained. A separate DELETE attempt was rejected with the same SQLSTATE and also rolled back to zero sentinel rows. The TRUNCATE privilege check returned false. The source/default branch was not used for these mutation attempts.

Catalog and Commerce runtime LOGIN connections were also exercised on the restored branch. Catalog runtime could read/insert catalog products and could not TRUNCATE them. Commerce runtime could read/insert orders and could not TRUNCATE the audit table. CIL runtime LOGIN connection and schema usage were verified; full service-level CIL operations were not exercised.

## Encryption and transport evidence

Neon documents AES-256 encryption for data stored on its NVMe volumes and mandatory SSL/TLS for database connections:
https://github.com/neondatabase/website/blob/main/content/docs/security/security-overview.md

The provider API did not expose a snapshot-specific encryption metadata field during this run. The provider's storage encryption statement is recorded as provider-level evidence, not as an independently inspected per-snapshot encryption flag.

## Acceptance boundary — REL-03 remains IN_PROGRESS

Verified in staging:
- A fresh manual snapshot was created and restored to a separate ready branch without replacing the source.
- All 11 databases, 82 table row counts, 257 indexes, 301 constraints and 10 triggers matched.
- All 301 constraints and 46 foreign keys on the restored branch were validated.
- Catalog, Commerce and CIL migration revisions matched source and restore.
- Supabase staging has 23 applied migrations, 16/16 private application tables with RLS, and 16 policies.
- Commerce audit owner/runtime separation and database-trigger rejection of UPDATE/DELETE were exercised on the isolated restored branch.

Not accepted / still blocking:
1. The staging dataset contains no orders, order items, inventory movements, payment webhooks or refund attempts; a representative transaction/reconciliation invariant test is still required.
2. The Supabase service group roles remain NOLOGIN; dedicated least-privilege LOGINs, secret-manager bindings and real deployed Identity Learning/Twin/BFF connections remain absent.
3. The provider API did not expose snapshot-specific encryption metadata; the accountable security/reliability reviewer must accept the provider evidence or require a separately verifiable encrypted backup artifact.
4. Independent database/security review and accountable database/reliability owner sign-off remain outstanding.
5. This is staging evidence, not production backup/restore certification or measured production RPO/RTO.

No release gate is passed by this report. Keep REL-03 `in_progress`, retain `verified_commit: null`, and do not merge or mark the gate passed until the remaining evidence and accountable review are complete.


## Additional isolated schema-invariant tests — 2026-12-06

After the initial source/restore comparison, additional transactions were executed only against restored branch `br-late-sun-bhwzoy9y`, using the actual `cirvanna_catalog_runtime` and `cirvanna_commerce_runtime` LOGIN roles.

**Positive fixture transaction (explicit savepoint and rollback):**
- Catalog: inserted one product and one product variant; both were visible inside the transaction; both returned to zero after rollback.
- Commerce: inserted one synthetic merchant, listing, variant, order, order item, stock reservation, inventory movement, payment webhook event and refund attempt. Each count was one inside the transaction; all nine counts returned to zero after rollback.

**Negative database invariant tests (each transaction rolled back):**
- Variant `reserved_qty > on_hand`: rejected by `ck_commerce_variant_reservation_bounds`.
- Order item `quantity=0`: rejected by `ck_commerce_order_item_quantity_positive`.
- Duplicate payment webhook `event_id`: rejected by primary-key uniqueness, SQLSTATE `23505`.
- Duplicate order idempotency key for the same buyer: rejected by `uq_commerce_order_idempotency`, SQLSTATE `23505`.
- CAL audit UPDATE and DELETE: rejected by immutable trigger, SQLSTATE `55000`; follow-up queries confirmed zero sentinel rows remained.
- Catalog runtime could not TRUNCATE catalog products; Commerce runtime could not TRUNCATE CAL purchase audits.

These tests prove the restored PostgreSQL schema and the tested runtime-role ACL/trigger boundaries for the exercised cases. They are synthetic database-level fixtures, not real service/API transactions, not a Stripe payment, not a Shopify inventory reservation, and not evidence of production order/payment/inventory reconciliation. No fixture rows remain in the restored branch.
