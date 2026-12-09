from datetime import datetime, timedelta, timezone
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages" / "identity-intelligence"))

from catacaci.cil_outcomes import (  # noqa: E402
    CalShowEvidence, CILOutcomeLedger, ConsentEvidence, ExplicitSuitabilityReport,
    SuitabilityOutcome, aggregate_suitability_cohort, append_suitability_report,
)

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
TOKEN = "hmac-sha256:" + "a" * 64


def fixtures(**overrides):
    consent = ConsentEvidence("consent-1", "recommendation_outcome_learning", True, NOW - timedelta(days=1), NOW + timedelta(days=1))
    cal = CalShowEvidence("cal-1", TOKEN, "candidate-1", "product-1", "c" * 64, "SHOW", NOW - timedelta(minutes=1), NOW + timedelta(minutes=10))
    values = dict(event_id="event-1", contributor_token=TOKEN, cohort_key="market:KE|category:tops", candidate_id="candidate-1", product_id="product-1", context_digest="c" * 64, outcome=SuitabilityOutcome.SUITABLE, reason_code="fit_reported_good", occurred_at=NOW, consent_receipt_id="consent-1", cal_receipt_id="cal-1")
    values.update(overrides)
    return consent, cal, ExplicitSuitabilityReport(**values)


def append(ledger, consent, cal, report):
    return append_suitability_report(ledger, report, consent=consent, cal_receipt=cal, verify_consent=lambda _: True, verify_cal_receipt=lambda _: True)


class CILOutcomeAdapterTests(unittest.TestCase):
    def test_explicit_report_requires_live_purpose_bound_consent_and_exact_cal_show(self):
        consent, cal, report = fixtures()
        self.assertEqual(len(append(CILOutcomeLedger(), consent, cal, report).events), 1)

    def test_revoked_or_wrong_purpose_consent_fails_closed(self):
        consent, cal, report = fixtures()
        revoked = ConsentEvidence(consent.receipt_id, consent.purpose, True, NOW-timedelta(days=1), NOW+timedelta(days=1), NOW-timedelta(seconds=1))
        wrong = ConsentEvidence(consent.receipt_id, "personalization", True, consent.granted_at, consent.expires_at)
        with self.assertRaisesRegex(PermissionError, "revoked"):
            append(CILOutcomeLedger(), revoked, cal, report)
        with self.assertRaisesRegex(PermissionError, "purpose-bound"):
            append(CILOutcomeLedger(), wrong, cal, report)

    def test_cal_block_review_or_candidate_mismatch_cannot_enter_cil(self):
        consent, cal, report = fixtures()
        mismatch = CalShowEvidence(cal.receipt_id, TOKEN, "other-candidate", cal.product_id, cal.context_digest, "SHOW", cal.issued_at, cal.expires_at)
        blocked = CalShowEvidence(cal.receipt_id, TOKEN, cal.candidate_id, cal.product_id, cal.context_digest, "BLOCK", cal.issued_at, cal.expires_at)
        with self.assertRaisesRegex(PermissionError, "exact subject"):
            append(CILOutcomeLedger(), consent, mismatch, report)
        with self.assertRaisesRegex(PermissionError, "exact subject"):
            append(CILOutcomeLedger(), consent, blocked, report)

    def test_implicit_click_or_purchase_signal_is_not_a_suitability_report(self):
        consent, cal, report = fixtures(source="purchase")
        with self.assertRaisesRegex(PermissionError, "explicit customer"):
            append(CILOutcomeLedger(), consent, cal, report)

    def test_event_replay_is_idempotent_but_payload_mutation_is_rejected(self):
        consent, cal, report = fixtures()
        first = append(CILOutcomeLedger(), consent, cal, report)
        self.assertIs(append(first, consent, cal, report), first)
        changed = ExplicitSuitabilityReport(**{**report.__dict__, "outcome": SuitabilityOutcome.NOT_SUITABLE})
        with self.assertRaisesRegex(ValueError, "different payload"):
            append(first, consent, cal, changed)

    def test_one_contributor_cannot_repeat_within_same_cohort(self):
        consent, cal, report = fixtures()
        first = append(CILOutcomeLedger(), consent, cal, report)
        second = ExplicitSuitabilityReport(**{**report.__dict__, "event_id": "event-2", "candidate_id": "candidate-2", "product_id": "product-2", "cal_receipt_id": "cal-2"})
        cal2 = CalShowEvidence("cal-2", TOKEN, "candidate-2", "product-2", report.context_digest, "SHOW", NOW-timedelta(minutes=1), NOW+timedelta(minutes=10))
        with self.assertRaisesRegex(ValueError, "once per cohort"):
            append(first, consent, cal2, second)

    def test_aggregate_suppresses_under_30_and_refuses_lower_threshold(self):
        _, _, report = fixtures()
        rows = tuple(ExplicitSuitabilityReport(**{**report.__dict__, "event_id": f"e-{i}", "contributor_token": "hmac-sha256:" + f"{i:064x}"}) for i in range(29))
        result = aggregate_suitability_cohort(rows)
        self.assertTrue(result.suppressed)
        self.assertIsNone(result.suitability_rate)
        with self.assertRaisesRegex(ValueError, "30-contributor"):
            aggregate_suitability_cohort(rows, minimum_contributors=20)

    def test_30_distinct_contributors_produce_only_aggregate_rate(self):
        _, _, report = fixtures()
        rows = tuple(ExplicitSuitabilityReport(**{**report.__dict__, "event_id": f"e-{i}", "contributor_token": "hmac-sha256:" + f"{i:064x}", "outcome": SuitabilityOutcome.SUITABLE if i % 2 == 0 else SuitabilityOutcome.NOT_SUITABLE}) for i in range(30))
        result = aggregate_suitability_cohort(rows)
        self.assertFalse(result.suppressed)
        self.assertEqual(result.contributor_count, 30)
        self.assertEqual(result.suitability_rate, 0.5)


if __name__ == "__main__":
    unittest.main()
