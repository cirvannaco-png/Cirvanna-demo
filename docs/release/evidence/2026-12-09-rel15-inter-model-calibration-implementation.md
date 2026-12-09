# REL-15 implementation promotion — 2026-12-09

**Gate:** REL-15 — Decision quality and inter-model recommendation calibration  
**Status:** IN_PROGRESS; not passed  
**Verified main commit:** `736bca1e5a6e74e85e19415d8d99f3f4d1bf2d70`

## Merged implementation

- PR #455 merged at `645fa02ec48ff45697555ef52ccfe7994640955b`.
- PR #457 merged at `736bca1e5a6e74e85e19415d8d99f3f4d1bf2d70`.
- `tools/pnelly_evaluation/inter_model_calibration.py` now fits an independent isotonic calibrator for each recommendation model, reports Brier score and expected calibration error, and provides market/category slices.
- Calibration and holdout participants must be disjoint.
- Calibration observations must not cross the frozen time boundary; holdout observations must be strictly later.
- Every model must use the identical case/candidate pool in both calibration and holdout splits.
- Raw scores are not blended and the report explicitly disallows model-superiority claims.

## Exact-head CI

- PR #455: Architecture and evaluator checks completed successfully.
- PR #457: Architecture and evaluator checks completed successfully.
- PR #457 specifically closed a temporal leakage and calibration-pool parity gap found during self-review of #455.

## Remaining acceptance blockers

This is an executable evaluation foundation, not empirical calibration certification. The real human-reviewed dataset remains unprovided/empty; randomized exposure and explicit outcome capture are not connected; durable pre-response CAL receipt monitoring, privacy-safe observed-fit outcome metrics, uncertainty intervals on a representative untouched holdout, signed model-risk approval and alert ownership remain outstanding. No recommendation accuracy or superiority claim is made.

## Review boundary

The GitHub Codex review integration reported quota exhaustion during #455/#457. The implementation was manually inspected and exact-head CI passed; no independent third-party model-risk review is claimed.
