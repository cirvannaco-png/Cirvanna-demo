from app.rotation_state import RotationSnapshot, advance_rotation_snapshot
import pytest


def snapshot():
    return RotationSnapshot("verified-user", 4, 2, "2026-12-01", ("item-1",), "previous-request")


def next_state():
    return {"cycle_number": 2, "cycle_started_at": "2026-12-01", "seen_item_ids": ["item-1", "item-2"]}


def advance(current=None, **overrides):
    args = dict(
        verified_subject_key="verified-user",
        expected_revision=4,
        request_id="request-2",
        next_state=next_state(),
        eligible_item_ids=("item-1", "item-2", "item-3"),
    )
    args.update(overrides)
    return advance_rotation_snapshot(current or snapshot(), **args)


def test_rotation_transition_is_versioned_and_owner_bound():
    updated = advance()
    assert updated.revision == 5
    assert updated.seen_item_ids == ("item-1", "item-2")
    assert updated.last_request_id == "request-2"


def test_cross_subject_state_is_rejected():
    with pytest.raises(PermissionError, match="verified Commerce subject"):
        advance(verified_subject_key="another-user")


def test_stale_revision_is_rejected_for_cas_retry():
    with pytest.raises(RuntimeError, match="revision conflict"):
        advance(expected_revision=3)


def test_replayed_request_is_idempotent():
    current = RotationSnapshot("verified-user", 4, 2, "2026-12-01", ("item-1",), "request-2")
    assert advance(current=current) is current


def test_state_cannot_reference_foreign_or_inactive_wardrobe_items():
    with pytest.raises(PermissionError, match="outside the verified active wardrobe"):
        advance(next_state={"cycle_number": 2, "cycle_started_at": "2026-12-01", "seen_item_ids": ["other-user-item"]})


def test_duplicate_seen_ids_and_invalid_cycle_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        advance(next_state={"cycle_number": 2, "cycle_started_at": "2026-12-01", "seen_item_ids": ["item-1", "item-1"]})
    with pytest.raises(ValueError, match="positive integer"):
        advance(next_state={"cycle_number": True, "cycle_started_at": "2026-12-01", "seen_item_ids": []})
