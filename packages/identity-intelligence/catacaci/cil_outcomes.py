"""Consent- and CAL-bound intake for explicit recommendation suitability outcomes.

This is a validation boundary, not a storage adapter or a claim that real
provider/service identities are deployed. The caller must verify canonical
consent and CAL receipts before appending an event.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import re
from typing import Callable


_TOKEN = re.compile(r"^hmac-sha256:[0-9a-f]{64}$")
_REASON = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class SuitabilityOutcome(str, Enum):
    SUITABLE = "suitable"
    NOT_SUITABLE = "not_suitable"


@dataclass(frozen=True)
class ConsentEvidence:
    receipt_id: str
    purpose: str
    granted: bool
    granted_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class CalShowEvidence:
    receipt_id: str
    subject_token: str
    candidate_id: str
    product_id: str
    context_digest: str
    verdict: str
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class ExplicitSuitabilityReport:
    event_id: str
    contributor_token: str
    cohort_key: str
    candidate_id: str
    product_id: str
    context_digest: str
    outcome: SuitabilityOutcome
    reason_code: str
    occurred_at: datetime
    consent_receipt_id: str
    cal_receipt_id: str
    source: str = "customer_explicit"


@dataclass(frozen=True)
class CILOutcomeLedger:
    """Immutable event ledger value; persistence must enforce atomic idempotency."""

    events: tuple[ExplicitSuitabilityReport, ...] = ()


def _aware(value: datetime, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")


def validate_suitability_report(
    report: ExplicitSuitabilityReport,
    *,
    consent: ConsentEvidence,
    cal_receipt: CalShowEvidence,
    verify_consent: Callable[[ConsentEvidence], bool],
    verify_cal_receipt: Callable[[CalShowEvidence], bool],
) -> None:
    """Validate explicit feedback against active purpose consent and exact CAL SHOW."""
    if not isinstance(report, ExplicitSuitabilityReport):
        raise ValueError("report must be an ExplicitSuitabilityReport")
    for field in ("event_id", "cohort_key", "candidate_id", "product_id", "context_digest"):
        value = getattr(report, field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be non-empty")
    if not _TOKEN.fullmatch(report.contributor_token):
        raise ValueError("contributor_token must be an opaque HMAC-SHA256 pseudonym")
    if report.source != "customer_explicit":
        raise PermissionError("only explicit customer suitability reports may enter CIL")
    if not isinstance(report.outcome, SuitabilityOutcome):
        raise ValueError("outcome must be an explicit suitability value")
    if not _REASON.fullmatch(report.reason_code):
        raise ValueError("reason_code must be a controlled lowercase code")
    _aware(report.occurred_at, "occurred_at")
    _aware(consent.granted_at, "consent.granted_at")
    _aware(consent.expires_at, "consent.expires_at")
    if consent.revoked_at is not None:
        _aware(consent.revoked_at, "consent.revoked_at")
    _aware(cal_receipt.issued_at, "cal_receipt.issued_at")
    _aware(cal_receipt.expires_at, "cal_receipt.expires_at")

    if consent.receipt_id != report.consent_receipt_id:
        raise PermissionError("consent receipt does not match report")
    if consent.purpose != "recommendation_outcome_learning" or consent.granted is not True:
        raise PermissionError("purpose-bound recommendation outcome consent is required")
    if consent.granted_at > report.occurred_at or consent.expires_at <= report.occurred_at:
        raise PermissionError("consent was not active when the report was submitted")
    if consent.revoked_at is not None and consent.revoked_at <= report.occurred_at:
        raise PermissionError("consent was revoked before the report was submitted")
    if not verify_consent(consent):
        raise PermissionError("canonical consent receipt verification failed")

    if cal_receipt.receipt_id != report.cal_receipt_id:
        raise PermissionError("CAL receipt does not match report")
    if (
        cal_receipt.verdict != "SHOW"
        or cal_receipt.subject_token != report.contributor_token
        or cal_receipt.candidate_id != report.candidate_id
        or cal_receipt.product_id != report.product_id
        or cal_receipt.context_digest != report.context_digest
    ):
        raise PermissionError("report is not bound to the exact subject, candidate, product and CAL SHOW context")
    if cal_receipt.issued_at > report.occurred_at or cal_receipt.expires_at <= report.occurred_at:
        raise PermissionError("CAL SHOW receipt was not valid when the report was submitted")
    if not verify_cal_receipt(cal_receipt):
        raise PermissionError("canonical CAL receipt verification failed")


def append_suitability_report(
    ledger: CILOutcomeLedger,
    report: ExplicitSuitabilityReport,
    *,
    consent: ConsentEvidence,
    cal_receipt: CalShowEvidence,
    verify_consent: Callable[[ConsentEvidence], bool],
    verify_cal_receipt: Callable[[CalShowEvidence], bool],
) -> CILOutcomeLedger:
    """Append idempotently; changed-payload replay and duplicate cohort contributors fail."""
    if not isinstance(ledger, CILOutcomeLedger):
        raise ValueError("ledger must be a CILOutcomeLedger")
    validate_suitability_report(
        report, consent=consent, cal_receipt=cal_receipt,
        verify_consent=verify_consent, verify_cal_receipt=verify_cal_receipt,
    )
    for existing in ledger.events:
        if existing.event_id == report.event_id:
            if existing == report:
                return ledger
            raise ValueError("event_id replayed with a different payload")
        if existing.contributor_token == report.contributor_token and existing.cohort_key == report.cohort_key:
            raise ValueError("contributor may report only once per cohort")
    return CILOutcomeLedger(events=ledger.events + (report,))


@dataclass(frozen=True)
class CohortAggregate:
    cohort_key: str
    contributor_count: int
    suitability_rate: float | None
    suppressed: bool
    reason_code: str


def aggregate_suitability_cohort(
    reports: tuple[ExplicitSuitabilityReport, ...],
    *,
    minimum_contributors: int = 30,
) -> CohortAggregate:
    """Return aggregate-only outcome; fewer than 30 distinct contributors is suppressed."""
    if not isinstance(reports, tuple):
        raise ValueError("reports must be a tuple")
    if not isinstance(minimum_contributors, int) or isinstance(minimum_contributors, bool) or minimum_contributors < 30:
        raise ValueError("minimum_contributors cannot be lower than the 30-contributor privacy floor")
    if not reports:
        return CohortAggregate("", 0, None, True, "CIL_NO_OBSERVATIONS")
    if any(not isinstance(item, ExplicitSuitabilityReport) for item in reports):
        raise ValueError("reports must contain explicit suitability reports")
    cohorts = {item.cohort_key for item in reports}
    if len(cohorts) != 1:
        raise ValueError("one aggregate call must contain a single cohort")
    if len({item.event_id for item in reports}) != len(reports):
        raise ValueError("event IDs must be unique")
    if len({item.contributor_token for item in reports}) != len(reports):
        raise ValueError("each contributor may contribute only once per cohort")
    count = len(reports)
    key = reports[0].cohort_key
    if count < minimum_contributors:
        return CohortAggregate(key, count, None, True, "CIL_MINIMUM_COHORT_NOT_MET")
    rate = sum(item.outcome is SuitabilityOutcome.SUITABLE for item in reports) / count
    return CohortAggregate(key, count, rate, False, "CIL_COHORT_AGGREGATED")
