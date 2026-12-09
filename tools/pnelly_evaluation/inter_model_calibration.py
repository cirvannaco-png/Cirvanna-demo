"""Participant-disjoint, out-of-time calibration for recommendation models.

Each model is calibrated independently. This module never blends raw scores or
allows calibration/holdout overlap; it reports descriptive metrics only.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from statistics import mean


@dataclass(frozen=True)
class ModelJudgment:
    subject_key: str
    case_key: str
    candidate_key: str
    model_id: str
    score: float
    relevant: bool
    observed_at: datetime
    market: str
    category: str


@dataclass(frozen=True)
class IsotonicCalibrator:
    upper_bounds: tuple[float, ...]
    probabilities: tuple[float, ...]

    def predict(self, score: float) -> float:
        if not isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError("score must be finite and in [0, 1]")
        index = min(bisect_left(self.upper_bounds, score), len(self.probabilities) - 1)
        return self.probabilities[index]


def _validate_rows(rows: tuple[ModelJudgment, ...], label: str) -> None:
    if not isinstance(rows, tuple) or not rows:
        raise ValueError(f"{label} rows must be a non-empty tuple")
    keys = set()
    for row in rows:
        if not isinstance(row, ModelJudgment):
            raise ValueError(f"{label} rows must contain ModelJudgment values")
        for field in ("subject_key", "case_key", "candidate_key", "model_id", "market", "category"):
            value = getattr(row, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be non-empty")
        if isinstance(row.score, bool) or not isinstance(row.score, (int, float)) or not isfinite(row.score) or not 0 <= row.score <= 1:
            raise ValueError("score must be finite and in [0, 1]")
        if not isinstance(row.relevant, bool):
            raise ValueError("relevant must be a human-reviewed boolean label")
        if not isinstance(row.observed_at, datetime) or row.observed_at.tzinfo is None or row.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        key = (row.case_key, row.candidate_key, row.model_id)
        if key in keys:
            raise ValueError("duplicate model/case/candidate judgment")
        keys.add(key)


def _fit_isotonic(rows: tuple[ModelJudgment, ...]) -> IsotonicCalibrator:
    grouped: dict[float, list[int]] = {}
    for row in rows:
        bucket = grouped.setdefault(float(row.score), [0, 0])
        bucket[0] += int(row.relevant)
        bucket[1] += 1
    blocks: list[list[float]] = []
    for score in sorted(grouped):
        positives, count = grouped[score]
        blocks.append([score, score, float(positives), float(count)])
        while len(blocks) >= 2:
            left, right = blocks[-2], blocks[-1]
            if left[2] / left[3] <= right[2] / right[3]:
                break
            blocks[-2:] = [[left[0], right[1], left[2] + right[2], left[3] + right[3]]]
    upper = tuple(block[1] for block in blocks)
    probabilities = tuple(block[2] / block[3] for block in blocks)
    return IsotonicCalibrator(upper, probabilities)


def _metrics(rows: tuple[ModelJudgment, ...], calibrator: IsotonicCalibrator) -> dict:
    pairs = [(calibrator.predict(float(row.score)), int(row.relevant)) for row in rows]
    brier = mean((probability - label) ** 2 for probability, label in pairs)
    bins: dict[int, list[tuple[float, int]]] = {}
    for probability, label in pairs:
        index = min(int(probability * 10), 9)
        bins.setdefault(index, []).append((probability, label))
    ece = sum(len(values) / len(pairs) * abs(mean(p for p, _ in values) - mean(y for _, y in values)) for values in bins.values())
    return {"sample_count": len(rows), "brier_score": brier, "expected_calibration_error": ece}


def calibrate_models_on_holdout(
    *,
    calibration_rows: tuple[ModelJudgment, ...],
    holdout_rows: tuple[ModelJudgment, ...],
    holdout_after: datetime,
) -> dict:
    """Fit one calibrator per model and evaluate on the untouched shared holdout."""
    _validate_rows(calibration_rows, "calibration")
    _validate_rows(holdout_rows, "holdout")
    if not isinstance(holdout_after, datetime) or holdout_after.tzinfo is None or holdout_after.utcoffset() is None:
        raise ValueError("holdout_after must be timezone-aware")
    calibration_subjects = {row.subject_key for row in calibration_rows}
    holdout_subjects = {row.subject_key for row in holdout_rows}
    if calibration_subjects & holdout_subjects:
        raise ValueError("calibration and holdout participants must be disjoint")
    if any(row.observed_at > holdout_after for row in calibration_rows):
        raise ValueError("calibration observations must not cross the frozen time boundary")
    if any(row.observed_at <= holdout_after for row in holdout_rows):
        raise ValueError("holdout observations must be strictly after the frozen time boundary")
    calibration_models = {row.model_id for row in calibration_rows}
    holdout_models = {row.model_id for row in holdout_rows}
    if calibration_models != holdout_models:
        raise ValueError("every model must have both calibration and holdout rows")
    def candidate_keys(rows):
        return {(row.case_key, row.candidate_key) for row in rows}
    for label, rows, models in (
        ("calibration", calibration_rows, calibration_models),
        ("holdout", holdout_rows, holdout_models),
    ):
        expected = candidate_keys(rows)
        for model in models:
            actual = {(row.case_key, row.candidate_key) for row in rows if row.model_id == model}
            if actual != expected:
                raise ValueError(f"all models must be evaluated on the identical {label} candidate pool")
    reports = {}
    for model in sorted(calibration_models):
        calibrator = _fit_isotonic(tuple(row for row in calibration_rows if row.model_id == model))
        evaluated = tuple(row for row in holdout_rows if row.model_id == model)
        reports[model] = {
            "calibrator": {"upper_bounds": list(calibrator.upper_bounds), "probabilities": list(calibrator.probabilities)},
            "holdout": _metrics(evaluated, calibrator),
            "market_category": {},
        }
        slices = sorted({(row.market, row.category) for row in evaluated})
        for market, category in slices:
            subset = tuple(row for row in evaluated if row.market == market and row.category == category)
            reports[model]["market_category"][f"{market}|{category}"] = _metrics(subset, calibrator)
    return {
        "status": "descriptive_holdout_only",
        "calibration_subject_count": len(calibration_subjects),
        "holdout_subject_count": len(holdout_subjects),
        "models": reports,
        "limitations": ["No model superiority claim", "No cross-model score blending", "Human-reviewed holdout only"],
    }
