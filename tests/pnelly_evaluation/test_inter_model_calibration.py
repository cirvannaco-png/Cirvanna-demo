from datetime import datetime, timedelta, timezone
import pytest

from tools.pnelly_evaluation.inter_model_calibration import ModelJudgment, calibrate_models_on_holdout

BOUNDARY = datetime(2026, 10, 1, tzinfo=timezone.utc)


def rows(subject, when, *, model_ids=("pnelly", "baseline")):
    result = []
    for model in model_ids:
        for index, (score, relevant) in enumerate(((0.9, True), (0.1, False), (0.8, True), (0.2, False))):
            result.append(ModelJudgment(subject, "case-1", f"candidate-{index}", model, score, relevant, when, "KE", "tops"))
    return tuple(result)


def test_calibrates_each_model_separately_on_identical_holdout_candidates():
    calibration = rows("cal-subject", BOUNDARY - timedelta(days=2))
    holdout = rows("holdout-subject", BOUNDARY + timedelta(days=1))
    report = calibrate_models_on_holdout(calibration_rows=calibration, holdout_rows=holdout, holdout_after=BOUNDARY)
    assert report["status"] == "descriptive_holdout_only"
    assert set(report["models"]) == {"pnelly", "baseline"}
    assert report["models"]["pnelly"]["holdout"]["sample_count"] == 4
    assert "KE|tops" in report["models"]["baseline"]["market_category"]


def test_participant_leakage_is_rejected():
    with pytest.raises(ValueError, match="participants must be disjoint"):
        calibrate_models_on_holdout(calibration_rows=rows("same", BOUNDARY-timedelta(days=1)), holdout_rows=rows("same", BOUNDARY+timedelta(days=1)), holdout_after=BOUNDARY)


def test_holdout_must_be_out_of_time():
    with pytest.raises(ValueError, match="strictly after"):
        calibrate_models_on_holdout(calibration_rows=rows("cal", BOUNDARY-timedelta(days=1)), holdout_rows=rows("hold", BOUNDARY), holdout_after=BOUNDARY)


def test_models_must_share_exact_candidate_pool():
    holdout = rows("hold", BOUNDARY+timedelta(days=1))
    holdout = tuple(row for row in holdout if not (row.model_id == "baseline" and row.candidate_key == "candidate-0"))
    with pytest.raises(ValueError, match="identical holdout candidate pool"):
        calibrate_models_on_holdout(calibration_rows=rows("cal", BOUNDARY-timedelta(days=1)), holdout_rows=holdout, holdout_after=BOUNDARY)


def test_duplicate_model_case_candidate_rows_are_rejected():
    calibration = rows("cal", BOUNDARY-timedelta(days=1))
    with pytest.raises(ValueError, match="duplicate"):
        calibrate_models_on_holdout(calibration_rows=calibration+(calibration[0],), holdout_rows=rows("hold", BOUNDARY+timedelta(days=1)), holdout_after=BOUNDARY)


def test_calibration_rows_must_not_cross_frozen_time_boundary():
    calibration = rows("cal", BOUNDARY + timedelta(seconds=1))
    with pytest.raises(ValueError, match="calibration observations must not cross"):
        calibrate_models_on_holdout(calibration_rows=calibration, holdout_rows=rows("hold", BOUNDARY+timedelta(days=1)), holdout_after=BOUNDARY)


def test_calibration_models_must_share_identical_candidate_pool():
    calibration = rows("cal", BOUNDARY-timedelta(days=1))
    calibration = tuple(row for row in calibration if not (row.model_id == "baseline" and row.candidate_key == "candidate-0"))
    with pytest.raises(ValueError, match="identical calibration candidate pool"):
        calibrate_models_on_holdout(calibration_rows=calibration, holdout_rows=rows("hold", BOUNDARY+timedelta(days=1)), holdout_after=BOUNDARY)
