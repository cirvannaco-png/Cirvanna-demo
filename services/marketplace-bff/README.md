# Cirvanna Marketplace BFF

**Status: deployable integration boundary; production remains gated on verified upstream services and identity-provider integration.**

This is the server-side browser boundary for marketplace browsing, visual discovery and the authenticated personal Wardrobe UI. It serves the marketplace UI, proxies public offers, forwards allowlisted account operations, routes natural-language search and consented Look It reference search to PNELLY, and exposes a request-scoped Complementer advisory through the verified Decision Gateway, and stops Click It at the BFF boundary until verified masking and publication attestation are released. It does not issue identities, hold user tokens in storage, bypass Commerce authorization, or invent fit/try-on results.

## Why this boundary exists

- No Catalog or Commerce service credential is embedded in the marketplace page. Catalog secrets remain in Catalog/Commerce service environments; the BFF uses only configured upstream URLs.
- The browser defaults to GET /api/commerce/marketplace/offers. Commerce returns only active offers from approved merchants with stock available. The BFF validates the canonical discovery envelope (`request_id`, exact `CaTaCaCi/CAL` authority, typed displayable/withheld collections and non-negative ranked count) before serializing any shopper response. Wardrobe recommendations apply the same envelope validation and additionally require candidate/product/offer/Catalog-version binding, CIL eligibility, CAL SHOW, and non-empty policy/arbitration/pipeline contract versions. Invalid or incomplete upstream evidence returns 502 without product details. The opaque request ID is returned for traceability; withheld candidate IDs and raw policy evidence remain private.
- `POST /api/vision/marketplace-search` remains a retrieval-only diagnostic: it returns only an aggregate candidate count with `PENDING_CAL`; no product details are released by this route.
- `POST /api/vision/conversational-discovery` is the product-facing PNELLY Describe It path. It resolves the signed Commerce user, delegates to the same wardrobe-aware `/v1/discover` flow as Wardrobe recommendations, uses active wardrobe items and only consented style feedback, and returns only verified CAL SHOW candidates after the current CIL rights/evidence gate. It never accepts a browser-supplied user ID.
- `POST /api/vision/complementer` resolves the Commerce subject and forwards a request-scoped advisory to the Decision Gateway with both internal and end-user credentials. The response is allowlisted to `advisory_only`; candidate, merchant, price and display-authority fields are not passed through. Complementer creates no durable personal memory and cannot authorize products.
- `POST /api/wardrobe/pnelly/daily-looks` creates three looks from the verified user's active wardrobe and current rotation state. The BFF stamps user-declared location/occasion/climate context at request time; the Decision Gateway evaluates EEPL before profile hydration or look composition. Missing/stale context returns REVIEW, policy violations return BLOCK, and neither result advances wardrobe rotation. PASS is not CAL display authorization.
- XARI_* and TARI_* remain legacy fallback aliases for the PNELLY retrieval adapter; no assistant secret is exposed in browser JavaScript.
- `POST /api/vision/look-it` first derives the subject from the signed Commerce session before parsing multipart data. It then validates one bounded reference file, creates a short-lived Identity `image_processing` + `look_it` consent bundle bound to one request resource, verifies the exact subject/bundle/resource/scopes/expiry, reads and forwards the reference to PNELLY, then revokes the whole request bundle. The UploadFile is closed at request completion; no durable image asset is created. If cleanup fails, the BFF suppresses the search result. It returns only candidate counts and validated outfit-component descriptions; product/offer details remain withheld pending CAL.
- `POST /api/vision/click-it` validates the signed-user/consent assertions, closes the upload without reading its bytes, and returns a private no-store 503 until the masking and resource-bound privacy-attestation pipeline is released. No photo is forwarded to Virtual Twin or Vision Intelligence.
- `/api/wardrobe/outfits` lists and creates saved looks; piece-level add/replace/remove operations are proxied to the Wardrobe service. The BFF derives the owner from Commerce `/me`, generates outfit/slot identifiers, and rejects cross-subject responses.
- `GET /sanctuary.html` serves the Primal Atelier × Living Couture entry experience; `GET /twin-onboarding.html` serves the capability-gated Twin journey. Both are no-store presentation pages and share repository-owned static assets.
- `GET /api/virtual-twin/me` derives the subject from the signed Commerce session, calls the internal Twin Registry owner-scoped list route, validates the returned schema, and exposes only Twin lifecycle/model metadata. It never returns source/mesh asset IDs, object keys or media URLs. The registry rechecks active consent and private-asset ownership before listing an active record. Configure `TWIN_REGISTRY_API_URL` and `TWIN_REGISTRY_API_TOKEN` as server-side secrets; do not put either in the browser.
- `POST /api/wardrobe/items/{item_id}/try-on` now derives the person-image asset and consent bundle from a fresh owner-scoped `POST /internal/v1/twins/authorize` response. Browser-supplied asset/consent IDs are compatibility hints only and must match the canonical record; they are never trusted as authority. The BFF verifies the exact active wardrobe item and its private image-storage consent, then forwards opaque IDs to the Virtual Try-On orchestrator, which independently verifies the `virtual_try_on` purpose scope, Twin ownership/version and asset bindings before and after inference. Public Twin list responses continue to omit all asset and consent identifiers. This endpoint renders one supported garment image per request; it is not a multi-garment full-outfit compositor.
- The Twin onboarding page uses the authenticated `GET /api/virtual-twin/capabilities` route only. It does not collect photos/video or create consent receipts. The current Twin API returns, at most, a single-still ephemeral pose skeleton; full-body reconstruction, persistent generation, independent validation, owner-scoped Twin status, private image persistence and a complete capture workflow remain unavailable. The page must keep capture locked until these dependencies are delivered and verified.
- The Wardrobe page exposes a per-look Complementer action. It sends only the user-invoked look summary and bounded garment descriptions; the response is rendered as request-scoped advice. Generic Helpful / Not for me reactions remain TAL observations. A separate user-selected value from the bounded aesthetic taxonomy can be saved to USI only with the exact active `profile_storage` receipt; it is tagged with request provenance and can influence later daily looks as a soft positive preference. Users can inspect, replace and deactivate PNELLY-owned preferences; each mutation is consent-bound and uses optimistic profile-version checks.
- `/api/style/color-profile` reads and writes the user's structured liked/disliked/best-version colour preferences through USI/TAL. The BFF derives the subject from Commerce `/me`; profile-storage consent is enforced by Identity Learning. The route does not perform objective complexion or undertone analysis.
- Account operations require the user's bearer token and are forwarded to Commerce. Commerce remains responsible for signature, issuer, audience, role, ownership, stock, checkout and payment validation.
- Customer cart read/add/update and checkout are additionally blocked unless `COMMERCE_CAL_PURCHASE_PROXY_ENABLED=true` is explicitly set and live Commerce `/ready` plus `/capabilities` confirm CAL Gateway, receipt signer, applied migrations and candidate-bound purchase authorization. The flag defaults off; the BFF rechecks readiness after authenticating the customer on every protected request. The browser unlocks Add to bag and checkout only after an authorized cart read; cart-line deletion remains available for cleanup.
- Only customer cart, saved-product, checkout and order routes are proxied. Admin, merchant-management, webhooks, cron, and internal endpoints are not exposed through this gateway.
- No CORS allowlist is added to this same-origin UI/API. Security headers include CSP, nosniff, no-referrer, frame denial, and disabled camera/microphone/geolocation.

## PNELLY Complementer feedback

- `POST /api/vision/complementer` derives the customer subject through Commerce `/me` and forwards the user token separately to the Decision Gateway. The result is advisory-only and contains no CAL display authorization or product offer.
- `POST /api/vision/complementer/feedback` requires a currently active, subject-owned Identity Learning `personalization` receipt. The BFF forwards an opaque request ID and the explicit `approved`/`rejected` reaction to `/v1/me/tal/events` using the same verified user session.
- The TAL value deliberately excludes the raw look description. It is retained as a private, idempotent learning observation with a 180-day event expiry.
- A durable TAL event is not automatically a changed USI/NPL preference or a CIL suitability outcome. A downstream, reviewed learning consumer must be implemented and validated before feedback changes recommendation ranking. CIL suitability ingestion still requires its own purpose-bound consent and candidate-bound CAL SHOW receipt.

## Partner portal boundary

- /brand-portal currently serves the merchant/seller onboarding and Commerce workspace. It is not a separate brand-owner tenant system.
- A dedicated distributor tenant, authorization graph and /distributor-portal are not implemented. Do not reuse a merchant role or grant distributor access from a brand-name field.
- The required organization/membership model, brand/distributor authorization relationships, tenant-scoped analytics and cross-tenant acceptance tests are specified in docs/architecture/brand-and-distributor-portals.md. Release gate REL-19 remains blocked until these APIs, portals and staging tests are delivered.

## Runtime configuration

Set through the deployment secret manager:

- CATALOG_API_URL: deployed canonical Catalog API base URL.
- COMMERCE_API_URL: deployed Commerce API base URL.
- MARKETPLACE_HTML_PATH: optional path override for a nonstandard container layout.
- WARDROBE_HTML_PATH: optional path override for the Wardrobe UI; the production image copies `apps/demo-web/wardrobe.html` to `/app/wardrobe.html` and sets this path explicitly.
- `CIRVANNA_REQUIRED_CONTEXT_FIELDS`, `CIRVANNA_EEPL_POLICY_ID`, `CIRVANNA_EEPL_POLICY_VERSION`, `CIRVANNA_ALLOWED_LOCATIONS`, `CIRVANNA_ALLOWED_OCCASIONS`, `CIRVANNA_ALLOWED_CLIMATES`, `CIRVANNA_MINIMUM_AGE`, `CIRVANNA_MAXIMUM_AGE`: configure the Decision Gateway's EEPL policy. Missing required or stale context routes the PNELLY daily-look request to REVIEW; do not treat EEPL PASS as CAL SHOW.
- PNELLY_API_URL and PNELLY_API_TOKEN: preferred paired assistant endpoint and bearer token. XARI_API_URL / XARI_API_TOKEN and TARI_API_URL / TARI_API_TOKEN remain compatibility fallbacks. A PNELLY URL never borrows an Xari/Tari token.

Non-local upstream URLs must use HTTPS without URL credentials, query strings or fragments. The /ready endpoint probes both upstream /ready endpoints and fails with HTTP 503 unless the catalog credential is configured and both services independently report ready. /health is liveness only.

## Run locally

From repository root:

    python -m pip install -r services/marketplace-bff/requirements.txt pytest
    cd services/marketplace-bff
    uvicorn app.main:app --host 127.0.0.1 --port 8083
    python -m pytest -q

Build the container from repository root:

    docker build -f services/marketplace-bff/Dockerfile -t cirvanna-marketplace-bff .

## Production release gates not solved by the BFF

Click It stays unavailable until the verified face-masking processor, resource-bound consent verifier, independent asset-bound privacy attestation, publication gate, and pinned Vision Intelligence model assets are deployed/configured. The current BFF closes uploads before reading or forwarding bytes; an HTML checkbox is not proof of durable consent. Candidate products remain hidden unless the response is authorized for display by the real CAL decision gateway.

A working proxy does not create a production marketplace by itself. The actual Cirvanna identity provider and token/session flow must be integrated in place of manual test-token entry. Real PostgreSQL migrations, backups/restores and concurrency checks, Stripe test-mode checkout/webhook/reconciliation, shipping/tax policy, refunds/returns, seller payouts and fulfilment, rate limits/alerts, privacy deletion/retention, and live origin/credential smoke tests remain explicit release gates. The marketplace must keep showing account/checkout and AI/try-on features as unavailable until those integrations are verified.

PNELLY's description and Look It responses contain candidate matches, not display authorization. Look It image bytes are not persisted by the BFF/Xari/Vision code paths; an optional external outfit-decomposition provider remains disabled unless its model/report pins and separate privacy-approval digest are configured and provider operation/retention are independently reviewed. The marketplace must apply the canonical decision flow before showing candidate product details. Offer-price comparison belongs to the Catalog/Commerce offer layer: the assistant must never generate merchant names, prices, currencies, stock or shipping estimates.
## Look It photographed-person consent

Look It accepts `no_people`, `adults_only`, or `contains_minor` only with explicit image-processing and Look It consent. For a minor-containing image, the BFF requires a separate photographed-person consent attestation and a purpose- and resource-bound guardian verification from Privacy Governance; the applicable child product-discovery policy must explicitly allow the purpose. Identity Learning records the minor declaration and `guardian_authorized` scopes in the short-lived resource-bound bundle, which PNELLY independently verifies. Xari forwards only the verified guardian boolean to Vision; it never forwards the raw guardian reference. Vision masks every detected face, including minor faces, before quality analysis, embedding or retrieval. Missing/uncertain guardian or policy evidence rejects before image decoding; no age estimation, face recognition, identity search, child Twin or child behavioural personalization is permitted. Minor images are never publicly published or shared. A detected face rejects a `no_people` request. The declaration is not age verification, and the detector cannot prove that no people are present.

## CAL purchase-proxy kill switch

Set `COMMERCE_CAL_PURCHASE_PROXY_ENABLED=false` by default. Enable only in a controlled non-production environment after candidate-bound purchase-receipt verification and audit persistence have passed. A missing flag, failed readiness probe, missing receipt signer, stale migration or disabled CAL Gateway keeps cart mutation and checkout fail-closed.


## Yoti age verification for shopper discovery

The same-origin BFF exposes `POST /api/age-evidence/sessions`, `POST /api/age-evidence/sessions/{session_id}/poll`, and `POST /api/age-evidence/sessions/{session_id}/revoke`. The BFF resolves the authenticated Commerce subject and proxies through the internal Decision Gateway; it never holds the Identity Learning orchestrator credential.

After a verified poll, the browser may attach the returned signed attestation to marketplace or Wardrobe discovery using headers `X-Cirvanna-Age-Attestation` (JSON), `X-Cirvanna-Age-Attestation-Signature`, and `X-Cirvanna-Age-Evidence-Request-ID`. The BFF checks subject, purpose and request binding before forwarding; the Gateway then verifies the signature and consumes the one-time JTI. Do not reuse an attestation for another request or shopper. The same three headers are forwarded by the BFF Commerce proxy only on cart/checkout purchase paths. One purchase authorization can cover up to 25 unique Catalog products; larger carts require separate requests and fresh attestations. If the attestation is absent, expired, revoked, replayed, or mismatched, age-restricted candidates remain withheld.

## Supabase browser authentication and iOS

The BFF authentication router provides:
- `GET /auth/login/google`, `/auth/login/apple`, and `/auth/login/microsoft` for provider redirects. Microsoft maps to Supabase's `azure` provider. OAuth authorization uses a server-generated PKCE verifier and state; pending verifiers are encrypted and consumed once. The short-lived `__Host-cirvanna_oauth_state` HttpOnly/Secure/SameSite=Lax cookie binds the callback to the browser that initiated the OAuth flow; email magic links are separately protected by their one-time mailbox token and may be opened on another device.
- `POST /auth/email/start` for a one-time email sign-in link. Configure the Supabase email template and redirect allowlist so the one-time `token_hash` returns to `/auth/callback`; the BFF exchanges it server-side.
- `GET /auth/callback` for one-time code/token confirmation and session creation.
- `GET /auth/session`, `POST /auth/refresh`, and `POST /auth/logout` for session introspection, serialized refresh-token rotation, and local Supabase session revocation.
- `POST /auth/ios/apple` for native iOS Sign in with Apple ID-token exchange. The iOS client must create a cryptographic nonce, send its SHA-256 hash to Apple, and submit the original nonce with Apple's ID token. Register the iOS bundle ID in Supabase's Apple Client IDs. The BFF returns only an opaque HttpOnly cookie, never the Supabase tokens.
- `GET /auth/providers` advertises supported sign-in methods.

Access and refresh tokens are encrypted using a dedicated Fernet key and stored in the private `auth_private.sessions` schema. Browser cookies contain only a random opaque session handle, are HttpOnly/Secure/SameSite=Lax and host-only, and use a 30-day sliding server-side session lifetime by default. Cookie-authenticated writes enforce an exact same-origin Origin check; cross-origin POST/PUT/PATCH/DELETE requests fail closed. Refresh requests lock the session row before using the rotating refresh token. The BFF verifies every access token against the configured JWKS and requires the configured issuer, audience, expiry, issued-at and subject claims; only ES256/RS256 are accepted. `app_role` is the application role claim; Supabase's reserved `role=authenticated` is not an app role.

### Required BFF secrets and database grants

Set these only in the approved deployment secret manager after provisioning a dedicated database login:
- `SUPABASE_URL=https://opmfudcofezmatqqsfho.supabase.co`
- `SUPABASE_PUBLISHABLE_KEY` (publishable/anon API key; never service_role)
- `SUPABASE_JWKS_URL=https://opmfudcofezmatqqsfho.supabase.co/auth/v1/.well-known/jwks.json`
- `SUPABASE_JWT_ISSUER=https://opmfudcofezmatqqsfho.supabase.co/auth/v1`
- `SUPABASE_JWT_AUDIENCE=authenticated`
- `AUTH_CALLBACK_URL=https://<approved-bff-host>/auth/callback`
- `AUTH_SESSION_DATABASE_URL` (dedicated BFF LOGIN user, member of `cirvanna_bff_auth`; never use the Supabase postgres owner credential)
- `AUTH_SESSION_ENCRYPTION_KEY` (Fernet key generated out-of-band; keep identical across BFF instances)
- `AUTH_EMAIL_DELIVERY_VERIFIED=true` only after a real staging email-link delivery and callback test has been completed.
- Optional `AUTH_SESSION_TTL_SECONDS` (default 2592000; permitted 3600–7776000)
- Optional `AUTH_POST_LOGIN_REDIRECT=/`

Apply `services/marketplace-bff/migrations/0001_auth_private_sessions.sql`, then create a separate LOGIN role and grant it membership in `cirvanna_bff_auth`. Do not expose `auth_private` through the Supabase Data API. Do not enable the custom access-token hook until its live-issued JWT claims are confirmed.

### Provider setup required outside the repository

- Google: create a Google OAuth web client; add `https://opmfudcofezmatqqsfho.supabase.co/auth/v1/callback` to its authorized redirect URIs; configure its client ID and secret in Supabase Auth.
- Apple web: configure an Apple Services ID, associated App ID, domain and callback `https://opmfudcofezmatqqsfho.supabase.co/auth/v1/callback`. Apple OAuth client secrets require rotation every six months. For native iOS, enable Sign in with Apple on the App ID and add the bundle ID to Supabase's Apple Client IDs. If both web and native are enabled, place the Services ID first in the Client IDs list.
- Microsoft: register an application in Microsoft Entra ID, add `https://opmfudcofezmatqqsfho.supabase.co/auth/v1/callback`, choose supported account types deliberately, and configure the client ID/secret in Supabase's Azure provider.
- Email: verify SMTP delivery, configure the BFF Site URL and callback redirect allowlist `https://<bff-host>/auth/callback?state=*`, and set the magic-link template to `<a href="{{ .SiteURL }}/auth/callback?token_hash={{ .TokenHash }}&type=email&next={{ .RedirectTo }}">Sign in</a>`. The BFF validates the nested `next` origin/path and consumes the associated one-time state before verifying the token hash.
- iOS app: use AuthenticationServices for native Apple sign-in, generate a per-request nonce, and use the bundle ID configured above. The repository currently contains the BFF integration contract; a native iOS app target, bundle identifier, Apple Developer credentials and device QA still need to be supplied before claiming a shipped iOS client. See `docs/mobile/ios-authentication.md` for the native Swift integration contract and device release checklist.

The BFF `/ready` endpoint now fails closed unless the auth database role can access both private tables, the exact staging JWKS returns an ES256/RS256 signing key, Supabase Auth `/settings` reports Google, Apple and Azure enabled, and email delivery has been explicitly smoke-tested. It also requires healthy Commerce and Catalog upstreams. Do not deploy the public BFF until real provider credentials, callback allowlists, the auth database login, encryption key, live JWT verification, upstream services and independent security review are all in place.

### Authentication abuse controls required before production

Configure rate limits at the approved edge/WAF for `/auth/login/*`, `/auth/email/start`, `/auth/refresh` and callback endpoints. Enforce per-IP and per-normalized-email limits, provider-specific quotas, abuse alerts and temporary backoff. Supabase Auth's own throttling is a second layer, not a substitute for edge controls. Verify 429 responses and recovery behaviour with an approved staging provider before enabling public sign-in. Do not log raw email addresses, OTP tokens, authorization codes, access tokens or refresh tokens.
- `CULTURAL_IDENTITY_SERVICE_URL` and `CULTURAL_IDENTITY_SERVICE_TOKEN`: private Cultural Identity service URL and dedicated internal bearer credential (at least 32 bytes). The BFF binds every declaration, list and retraction request to the Commerce-verified subject; browser-supplied user IDs are never accepted. Hard coverage declarations require explicit confirmation and are stored by Cultural Identity, not in the USI style-preference profile.
