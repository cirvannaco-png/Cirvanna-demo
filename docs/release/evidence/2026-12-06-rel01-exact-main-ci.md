# REL-01 exact-candidate CI evidence — 2026-12-06

**Gate:** REL-01 — Exact-candidate CI  
**Disposition:** Passed for the verified candidate commit below.  
**Verified candidate commit:** `b1616c75773b5478d8e79cd36a2bcc06c5054d16`  
**Canonical branch:** `main`  
**Change:** PR [#398](https://github.com/cirvannaco-png/Cirvanna-demo/pull/398), merged by squash.  
**Merge commit:** `b1616c75773b5478d8e79cd36a2bcc06c5054d16`

## Exact-commit hosted CI

GitHub Actions Architecture Validation passed on the exact `main` candidate SHA:

- Run: [47693943581](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47693943581)
- Event: `push`
- Head SHA: `b1616c75773b5478d8e79cd36a2bcc06c5054d16`
- Conclusion: `success`
- All 11 workflow steps completed successfully.

The workflow ran the ownership/source inventory checks, strict source-lineage audit, code-snippet inventory, source-boundary validation, canonical deployment inventory, rollback-record structure validation, release-gate registry validation, architecture tests, Intelligence Layer contract tests, and credential-pattern scan.

PR #398 changed only `scripts/scan_source_secrets.py` and `tests/architecture/test_secret_scanner.py`. Architecture Validation was the applicable required workflow for these paths. Service-specific workflows were not applicable to these two paths. The separate manual Release Candidate Readiness workflow is the final all-gates/rollback check; it is intentionally not used to certify REL-01 while other release gates remain open.

## Strict source archive and lineage audit

Executed on the exact verified main tree using:

```bash
python3 scripts/audit_source_lineage.py
```

No `--allow-unreconciled` option was supplied.

Results:

| Check | Result |
|---|---:|
| Archive sections | 31 |
| Source snapshots | 31 |
| Candidate files | 544 |
| Exact content matches | 519 |
| Trailing-whitespace-only differences | 1 |
| Documented syntax-repair differences | 5 |
| Approved historical exceptions | 19 |
| Source blocks not found | 0 |
| Unreconciled content differences | 0 |
| Unreconciled path count | 0 |

The audit concluded that archive, preserved snapshots, and all 544 candidate hash/provenance entries passed integrity checks.

## Exact-main local verification

All commands below were run after resetting the isolated checkout to the exact main SHA above.

| Verification | Result |
|---|---:|
| Architecture test suite | 274/274 passed |
| Intelligence Layer contract suite | 25/25 passed |
| Secret scanner regression suite | 14/14 passed |
| Architecture validator | Passed |
| Code-snippet inventory check | Passed |
| Source-boundary validator | Passed |
| Canonical stack inventory validator | Passed |
| Rollback evidence structure validator | Passed |
| Release-gate registry validator | Passed |
| Credential-pattern scan | Passed |
| `git diff --check` | Passed |

## Warnings, skips and scope review

- The lineage audit reported one whitespace-only difference, five documented syntax-repair differences, and 19 explicitly approved historical exceptions. There were zero missing source blocks and zero unreconciled differences; no unresolved lineage skip remains.
- The source-boundary validator states that its static guard does not replace dependency, build or runtime review. This is a scope limitation, not a skipped REL-01 check; deployment/runtime acceptance remains covered by the other release gates.
- Architecture validation explicitly reports that runtime source remains unpromoted. This is correct: REL-01 certifies exact-candidate CI and provenance, not production deployment.
- The rollback record remains `not_executed`; REL-01 validates its structure only. A real rollback exercise remains required by the operational recovery/release gates.
- The registry reported the other release gates open during this verification. This does not invalidate REL-01; the final release remains blocked until every required gate is independently satisfied.

## Review and authorization

The repository owner explicitly approved PR #398 and confirmed they are the sole human reviewer. Technical review and exact-main verification results were recorded on the PR before merge. No third-party review is represented.

## Acceptance decision

REL-01 acceptance is satisfied for verified candidate SHA `b1616c75773b5478d8e79cd36a2bcc06c5054d16`: the applicable exact-candidate hosted workflow passed, strict lineage audit passed without allowing unreconciled differences, source archive/snapshot/candidate integrity passed, and warnings/scope limitations were reviewed and documented.

This evidence does not certify production readiness or change the status of any other release gate.
