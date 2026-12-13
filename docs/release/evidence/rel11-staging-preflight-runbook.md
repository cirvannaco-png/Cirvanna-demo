# REL-11 deployed staging preflight

This workflow probes a real deployed Marketplace BFF over HTTPS. It is deliberately
non-mutating: it does not create accounts, write consent, seed catalog data, create
checkout sessions, or invoke payment providers.

## Run

1. Configure the repository Actions variable `REL11_STAGING_BASE_URL` to the
   HTTPS origin of the dedicated Cirvanna staging Marketplace BFF. Do not use a
   production URL.
2. Run **REL-11 deployed staging preflight** with workflow_dispatch on the exact
   candidate commit.
3. Retain the generated `rel11-staging-preflight.json` artifact and correlate
   its candidate SHA with the Render deployment commit.
4. Treat any failed probe as a release blocker. The readiness check requires
   Catalog, Commerce, the BFF auth database/RLS contract, JWKS, verified email
   delivery, and all configured web identity providers to be ready.

## What this proves

- The deployed BFF identifies itself and serves its marketplace page.
- The web authentication provider contract is present.
- The page has the expected same-origin and anti-cache/security headers and does
  not expose a shopper-pasted bearer-token field.
- Full BFF dependency readiness is true.
- Anonymous marketplace, cart, and checkout requests are rejected before
  protected Commerce work.

## What this does not prove

This is a preflight, **not REL-11 acceptance**. It does not exercise provider-issued
shopper login, persistent consent, authenticated catalog discovery and CAL SHOW
receipts, candidate-bound cart/checkout authorization, Stripe test-mode checkout,
webhook signature/idempotency/reconciliation, order persistence, or a browser
journey. Those steps require an independently provisioned staging test identity,
verified upstream services and Stripe test-mode configuration. Do not mark REL-11
passed from this preflight alone.

The artifact contains only the candidate SHA, staging origin, timestamps, HTTP
statuses and boolean contract results. Never add credentials, cookies, tokens,
customer identifiers, request bodies or raw upstream responses.
