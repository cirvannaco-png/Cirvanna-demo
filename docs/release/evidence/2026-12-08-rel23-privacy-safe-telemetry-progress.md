# REL-23 privacy-safe telemetry implementation progress — 2026-12-08

**Disposition: IN_PROGRESS / PARTIAL. No release-gate pass is claimed.**

**Canonical main before ledger promotion:** `6203bccc7ee7d4fa01d0d83d2387c6d974952366`  
**Implementation merge:** PR #438, merge commit `6203bccc7ee7d4fa01d0d83d2387c6d974952366`  
**Source candidate:** PR #397, reconciled onto current main through PR #438.

## Implemented on main

- Added opt-in OTLP/HTTP tracing to the shared HTTP observability package used by API Gateway and Marketplace BFF.
- Span attributes are deliberately limited to service name, HTTP method, route template and response status; request URL/query, headers, bodies, principals, user/asset identifiers, image data and exception messages are excluded.
- Collector endpoints must use HTTPS, reject embedded credentials/query/fragment, and match an explicit exact-DNS-host allowlist.
- OTLP headers are bounded and validated; exporter timeout is bounded; tracing stays disabled when no endpoint is configured and malformed configured values fail closed.
- Added focused regression tests and pinned OpenTelemetry dependencies for the two instrumented services.

## Exact-head validation

PR #438 head: `9ca536a7ceba1f78faf83c7c6e80d8bb2786a84c`

- Architecture Validation [47987767245](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767245): passed.
- Marketplace BFF checks [47987767343](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767343): passed.
- Privacy Governance checks [47987767195](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767195): passed.
- Decision gateway checks [47987767259](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767259): passed.
- Appearance look-session checks [47987767221](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767221): passed.
- Container image matrix [47987767342](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47987767342) was still running at merge. The Marketplace BFF image build step completed successfully; the API Gateway image build had not yet been observed.

## Remaining REL-23 acceptance

This is code-level instrumentation progress, not production telemetry acceptance. Outstanding requirements include an approved private collector and authenticated span delivery; instrumentation across every production service; central dashboards, SLOs and tested alert routes/notifications; named service owners and on-call; retention/access controls; and executed incident, backup/restore and rollback exercises tied to measured RPO/RTO.

**Gate decision:** REL-23 is promoted to **IN_PROGRESS** only. It is not passed. No collector, telemetry secret, private network, dashboard, alert route or production deployment was provisioned.
