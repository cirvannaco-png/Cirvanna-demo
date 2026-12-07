# REL-05 commerce test coverage and provider blockers

Date: 2026-12-07  
Base inspected: `04ff87c2782f4831e4029fc419f09f0d99d85a42`  
Scope: evidence inventory and promotion to in progress; not production certification.

## Existing implementation and automated coverage on the inspected main

The Commerce service implements Stripe-hosted checkout and reserves inventory before payment settlement. Its tests in `services/commerce-service/tests/test_commerce.py` include:

- `test_checkout_reserves_stock_idempotently_and_only_signed_paid_webhook_settles`: checkout idempotency, reservation accounting, signed paid-event settlement, outbox ownership event, and duplicate event replay.
- `test_stripe_webhook_rejects_invalid_signature_and_amount_mismatch`: invalid signatures and mismatched amount do not settle an order or release stock.
- Refund tests verify provider event identity, amount/currency matching, monotonic refund state and replay handling.
- `test_cron_expiry_requires_a_configured_constant_time_token` covers authorization for the expiry worker.
- The expiry implementation calls Stripe to confirm session expiry before releasing stock; an unknown provider state is intentionally not treated as expiry.

## Acceptance still outstanding

These tests are local deterministic tests, not evidence of a completed Stripe sandbox transaction. REL-05 remains short of acceptance until an end-to-end staging run records:

1. A Stripe test-mode Checkout Session created by the deployed Commerce service with exact KES amount/currency and order metadata.
2. Completion using Stripe's test payment methods, followed by a signed webhook delivered to the deployed endpoint and reconciled against the persisted order and inventory.
3. Provider-observed failed and expired sessions, duplicate delivery and invalid-signature rejection.
4. A provider timeout/ambiguous outcome showing that inventory remains reserved until a subsequent authoritative provider read resolves it.
5. Exact candidate SHA, redacted request/event IDs, Stripe account context (test mode only), and independently reviewed evidence.

No live-mode payment, production transaction, or production checkout enablement is authorized by this evidence record. Checkout remains gated by the other required release controls.

## Promotion decision

Promote REL-05 from `blocked` to `in_progress` because the core implementation and deterministic regression coverage exist and have identifiable staging acceptance work. Do not set `verified_commit`; do not mark the gate passed. The external Stripe sandbox run and independent payment-owner acceptance remain open.
