# REL-02 provider plan application — 2026-12-07

**Gate:** REL-02 — Approved infrastructure and ownership  
**Disposition:** In progress; not passed.  
**Main at start:** `72ed21afe22dc43180dbcd580a24c3637205a969`  
**Audit mode:** Provider configuration attempt and post-attempt verification. No database mutation or application deployment.

## Approved target

The approved owner/recovery baseline is recorded in `docs/release/evidence/2026-12-06-rel02-approved-recovery-policy.md`:

- Recovery owner: founder / repository owner.
- Target RPO: 15 minutes.
- Target RTO: 1 hour.
- Incident recipient: Cirvanna Render workspace owner contact `cirvanna.co@gmail.com`.
- Supabase: Pro organization plan, Frankfurt project, Small compute, 7-day PITR target.
- Render: Starter plan for the dedicated Cirvanna catalog service in Frankfurt.
- Deployment authorization: repository owner instructed execution to proceed without cost inquiries.

RPO/RTO are approved objectives only. They have not been demonstrated by a restore exercise.

## Render plan attempt

- Workspace: Cirvanna, `tea-d8p2p04vikkc7396a9jg`.
- Existing catalog service: `cirvanna-catalog-staging-bpqz`, ID `srv-dc46g7ijnfac73bm8g5g`.
- Existing service region: Frankfurt.
- Existing service plan after attempt: `free`.
- Existing deployment branch after attempt: `integration/private-identity-age-evidence-2026-11-25`.
- Existing auto-deploy setting: disabled.
- Existing health path: `/ready`.
- Existing IP allowlist: `0.0.0.0/0`.
- Dedicated Blueprint: `exs-dc3hqlhksfps73a4kg50`.

PR #404 added `render.rel02.yaml` to define only the existing catalog resource with the approved target branch `main`, Frankfurt region, Starter plan, Docker context and health check. Its Architecture check passed and it was merged as `72ed21afe22dc43180dbcd580a24c3637205a969`.

The existing Blueprint was pointed at that dedicated file and branch `main`. Render returned planning outcome `failed` with `need_payment_info`; no sync was created and no service change was applied. The existing service was re-read after the failed plan and remained on Free, on the old integration branch, with auto-deploy disabled.

The Blueprint was restored to its original configuration (`render.yaml`, branch `integration/private-identity-age-evidence-2026-11-25`, auto-sync disabled). Its existing catalog resource association was re-verified. The restore plan proposed creating a separate Intelligence staging service and required a manual `CIL_DATABASE_URL`; that unrelated service creation was deliberately not approved. No new service was created.

## Supabase plan status

- Organization: `cirvanna-cofe`? No. Canonical organization: `cirvanna-png's Org`, ID `jxqdiqnuqougxgfpmzee`.
- Current organization tier: `free`.
- Project: `cirvanna-staging`, ID `opmfudcofezmatqqsfho`, Frankfurt (`eu-central-1`), `ACTIVE_HEALTHY`.
- Connected Supabase actions expose project/organization inspection and project compute add-ons, but no organization subscription upgrade or payment-method operation.
- Supabase's official subscription instructions require changing the organization plan from its Billing settings. No plan change is claimed.

## Current blocker and safety

The target paid plans are owner-authorized, but the provider account cannot apply the Render service plan until payment information is present in the Cirvanna Render workspace. Supabase Pro also requires an organization billing action through its dashboard; no billing mutation is exposed by the connected Supabase actions.

No Midas service/database was reused. No Supabase schema, data, role, credential, or migration was changed. No Render environment variable or secret was changed. No service deploy was triggered. No duplicate service was created. The existing Render catalog service remains unchanged.

## Exact next action to close REL-02

1. Add/confirm a payment method in the Cirvanna Render workspace Billing page; then re-run the existing Blueprint plan and verify it proposes only the catalog service update to Starter on `main`. Approve only that reviewed plan, then verify the service's plan, branch, region, health and deploy state.
2. Upgrade the Supabase organization `jxqdiqnuqougxgfpmzee` to Pro in its organization Billing settings; then verify the organization tier, project compute size and PITR configuration.
3. Re-read both providers and update the canonical inventory. Keep REL-02 in progress until those provider states match the approved target.

This record does not certify database recovery (REL-03/REL-10), application deployment (REL-16), or production readiness.
