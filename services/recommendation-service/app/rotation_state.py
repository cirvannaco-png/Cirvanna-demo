"""Owner-bound, optimistic-concurrency contract for PNELLY wardrobe rotation state.

The caller must persist the returned snapshot in the canonical private store
using an atomic compare-and-swap on revision. This module does not pretend an
in-memory transition is durable storage.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RotationSnapshot:
    subject_key: str
    revision: int
    cycle_number: int
    cycle_started_at: str
    seen_item_ids: tuple[str, ...] = ()
    last_request_id: str | None = None


def advance_rotation_snapshot(
    current: RotationSnapshot,
    *,
    verified_subject_key: str,
    expected_revision: int,
    request_id: str,
    next_state: dict,
    eligible_item_ids: tuple[str, ...],
) -> RotationSnapshot:
    """Validate a BFF-computed rotation transition before durable CAS persistence."""
    if not isinstance(current, RotationSnapshot):
        raise ValueError("current must be a RotationSnapshot")
    if not verified_subject_key or current.subject_key != verified_subject_key:
        raise PermissionError("rotation state subject does not match verified Commerce subject")
    if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
        raise ValueError("expected_revision must be a non-negative integer")
    if current.revision != expected_revision:
        raise RuntimeError("rotation state revision conflict; reload canonical state")
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("request_id must be non-empty")
    if current.last_request_id == request_id:
        return current
    if not isinstance(next_state, dict):
        raise ValueError("next_state must be an object")
    cycle_number = next_state.get("cycle_number")
    cycle_started_at = next_state.get("cycle_started_at")
    seen = next_state.get("seen_item_ids")
    if not isinstance(cycle_number, int) or isinstance(cycle_number, bool) or cycle_number < 1:
        raise ValueError("next cycle_number must be a positive integer")
    if not isinstance(cycle_started_at, str) or len(cycle_started_at) != 10:
        raise ValueError("next cycle_started_at must be an ISO calendar date")
    from datetime import date
    try:
        date.fromisoformat(cycle_started_at)
    except ValueError as exc:
        raise ValueError("next cycle_started_at must be an ISO calendar date") from exc
    if not isinstance(seen, list) or any(not isinstance(item, str) or not item for item in seen):
        raise ValueError("next seen_item_ids must be an array of non-empty IDs")
    if len(seen) != len(set(seen)):
        raise ValueError("next seen_item_ids must be unique")
    eligible = set(eligible_item_ids)
    if any(item not in eligible for item in seen):
        raise PermissionError("rotation state cannot reference items outside the verified active wardrobe")
    return RotationSnapshot(
        subject_key=current.subject_key,
        revision=current.revision + 1,
        cycle_number=cycle_number,
        cycle_started_at=cycle_started_at,
        seen_item_ids=tuple(sorted(seen)),
        last_request_id=request_id,
    )
