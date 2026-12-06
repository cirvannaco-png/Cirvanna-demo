# REL-02 approved recovery policy and target topology — 2026-12-06

**Gate:** REL-02 — Approved infrastructure and ownership  
**Disposition:** In progress; not passed.  
**Canonical main at approval capture:** `1c46a0d576af5fb0c6c48fb22ab6a6e4e490af7f`  
**Authorization:** The repository owner instructed the team to proceed with the proposed infrastructure and recovery baseline, authorized deployment without cost inquiries, and authorized use of newly connected provider plugins. This record treats that instruction as approval of the baseline proposed immediately beforehand.

## Approved ownership and recovery objectives

- **Named recovery owner:** Kelson Kiiru (founder and repository owner).
- **Recovery Point Objective (RPO):** 15 minutes.
- **Recovery Time Objective (RTO):** 1 hour.
- **Incident/alert recipient:** `cirvanna.co@gmail.com`, the owner contact returned by the Cirvanna Render workspace.
- **Deployment/paid-plan authorization:** Approved to proceed without asking for cost estimates. No cost inquiry was made.

The RPO and RTO are approved service objectives, not claims that the current stack already meets them. They must be measured in an isolated restore and application recovery drill before the operational recovery gates can pass.

## Approved target infrastructure

| Layer | Approved target | Current verified state |
|---|---|---|
| Primary managed PostgreSQL | Existing Cirvanna Supabase project `opmfudcofezmatqqsfho`, Frankfurt (`eu-central-1`), Supabase Pro, 7-day PITR retention, at least Small compute | Organization `jxqdiqnuqougxgfpmzee` is still Free; project is `ACTIVE_HEALTHY`, PostgreSQL 17.12; paid plan/PITR not enabled or verified |
| Application compute | Existing Cirvanna Render catalog service `srv-dc46g7ijnfac73bm8g5g`, Frankfurt, Render Starter, deployed from `main` after release validation | Current plan Free; branch `integration/private-identity-age-evidence-2026-11-25`; auto-deploy disabled; latest live deploy commit `955c7d563144af2c40783992ae55d32221cc0606` |
| Dedicated Render Postgres | Not required in the approved topology; Supabase remains the database provider | No Cirvanna Render Postgres exists in the inspected workspace |
| Midas isolation | Midas resources remain outside Cirvanna's topology | `midas-shared-replacement-db` (`dpg-dc2s3kh42hec73914om0-a`) explicitly excluded |

No new isolated Supabase branch is created. The selected Cirvanna Supabase project remains the only approved database target. The existing Render catalog service is the only Cirvanna service identified in the Cirvanna workspace; other services and Midas resources are not repurposed.

## Provider evidence and recovery implications

Supabase's current documentation states:
- Free-tier projects should maintain off-site logical exports; automatic daily backups are provided on Pro, Team and Enterprise.
- PITR is an add-on for Pro, Team and Enterprise and requires at least Small compute.
- PITR archives WAL at two-minute intervals by default and documents a worst-case RPO of two minutes when enabled.
- A database restore makes the project inaccessible during restoration; storage objects are not included in database backups and need separate protection.

References:
- https://supabase.com/docs/guides/platform/backups
- https://supabase.com/docs/guides/platform/manage-your-usage/point-in-time-recovery

The approved 15-minute RPO is therefore compatible with the documented PITR granularity in principle, but it is not met by the current Free-tier configuration. The one-hour RTO remains unproven until a measured restore and application recovery drill succeeds. Storage objects, secrets, edge functions, auth settings, and other non-database configuration require separate inventory and recovery treatment.

## Fresh Render inventory

Read-only inspection of the Cirvanna workspace (`tea-d8p2p04vikkc7396a9jg`) confirms:
- Catalog service: `cirvanna-catalog-staging-bpqz` / `srv-dc46g7ijnfac73bm8g5g`.
- Region Frankfurt; current plan Free; Docker service rooted at `services/catalog-service`; health path `/ready`.
- Source repository `cirvannaco-png/Cirvanna-demo`; configured branch is the November integration branch, not `main`.
- Auto-deploy is disabled; the latest live deployment is commit `955c7d563144af2c40783992ae55d32221cc0606`.
- The only Render Postgres instance in this workspace is Midas-owned and expires 2026-12-24; it is excluded.

The service's public ingress allowlist is currently `0.0.0.0/0`. This is recorded as an explicit ingress-policy decision to validate against the catalog's intended public/private exposure; it is not silently represented as a restrictive network boundary.

## Execution status and hard limitations

The newly connected Supabase and Render integrations were used to re-check the organization, project, workspace, service inventory, Postgres inventory, and live deployment. The available Supabase controls expose organization/project inspection and database operations, but no organization subscription-upgrade action. The available Render controls expose inventory, deployment inspection/triggering, environment variables, and resource creation, but no mutation for changing the existing service's plan, source branch, auto-deploy policy, or IP allowlist.

Accordingly:
- The paid-plan baseline is owner-authorized, but neither Supabase Pro/PITR nor Render Starter has been applied.
- No service configuration change, database DDL/DML, migration, secret rotation, paid resource creation, or deployment was performed.
- No Midas resource was used.
- The gate remains in progress until the approved paid configuration is actually applied, its provider IDs/settings are re-read, and the final target topology is recorded.

## Remaining REL-02 completion actions

1. Apply Supabase Pro, Small compute and 7-day PITR to the existing Cirvanna project using the provider's supported subscription controls.
2. Apply Render Starter to the existing Cirvanna catalog service and update its source branch to the validated `main` delivery target; keep deployment controlled until the release candidate is verified.
3. Decide and apply the ingress allowlist consistent with the service's public/private exposure.
4. Re-read the provider configuration and record the final paid-plan, service, database, region, and alert routing inventory.
5. Verify alert delivery to the approved recipient.

This gate does not pass merely because the baseline is approved. Provider state must match the approved target before REL-02 can be marked passed. Database backup and restoration execution remain separate recovery acceptance work under the relevant recovery gates.
