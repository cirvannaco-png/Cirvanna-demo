from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import main


def test_preallocated_asset_id_lock_serializes_concurrent_transactions():
    url = os.getenv("ASSET_TEST_POSTGRES_URL", "").strip()
    if not url:
        pytest.skip("ASSET_TEST_POSTGRES_URL is configured only by the disposable PostgreSQL CI job")
    parsed = make_url(url)
    if parsed.host not in {"localhost", "127.0.0.1", "::1"}:
        pytest.skip("refusing to use a non-local PostgreSQL database")

    asset_id = "6e7a22a4-2f3b-4fb7-86a2-4a0e83dcf26d"
    engine = create_engine(url, pool_size=3, max_overflow=0)
    try:
        with Session(engine) as owner:
            main._lock_preallocated_asset_id(owner, asset_id)
            # A second transaction cannot acquire the same lock while the first
            # transaction is still doing provider I/O and committing metadata.
            with engine.connect() as contender:
                acquired = contender.execute(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:asset_id, 0))"),
                    {"asset_id": asset_id},
                ).scalar_one()
                assert acquired is False
            owner.commit()

        # Once the first metadata transaction commits, a retry can acquire the
        # same lock and safely inspect/reuse the deterministic object.
        with engine.connect() as contender:
            acquired = contender.execute(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:asset_id, 0))"),
                {"asset_id": asset_id},
            ).scalar_one()
            assert acquired is True
            contender.rollback()
    finally:
        engine.dispose()
