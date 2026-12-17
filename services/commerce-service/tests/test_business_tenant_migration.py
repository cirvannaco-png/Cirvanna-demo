"""Migration regression tests for typed business tenant foundation."""
import importlib.util
from pathlib import Path
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

MIGRATION_PATH = Path(__file__).parents[1] / "migrations/versions/20261217_0018_typed_business_tenant_foundation.py"
SPEC = importlib.util.spec_from_file_location("business_tenant_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_upgrade_backfills_only_existing_merchant_owner_relationships_and_audit_is_append_only():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE commerce_merchants (
                id VARCHAR(36) PRIMARY KEY, owner_user_id VARCHAR(128) NOT NULL,
                legal_name VARCHAR(180) NOT NULL, country_code VARCHAR(2) NOT NULL,
                state VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL
            )
        """))
        connection.execute(text("""
            INSERT INTO commerce_merchants (id, owner_user_id, legal_name, country_code, state, created_at)
            VALUES
            ('11111111-1111-4111-8111-111111111111', 'owner-a', 'A Ltd', 'KE', 'approved', '2026-12-01'),
            ('22222222-2222-4222-8222-222222222222', 'owner-b', 'B Ltd', 'UG', 'pending', '2026-12-02')
        """))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        orgs = connection.execute(text("""
            SELECT id, organization_type, verification_status, lifecycle_state
            FROM commerce_business_organizations ORDER BY id
        """)).all()
        assert orgs == [
            ("11111111-1111-4111-8111-111111111111", "merchant", "verified", "active"),
            ("22222222-2222-4222-8222-222222222222", "merchant", "pending", "pending"),
        ]
        memberships = connection.execute(text("""
            SELECT organization_id, subject_user_id, role, status
            FROM commerce_business_memberships ORDER BY organization_id
        """)).all()
        assert memberships == [
            ("11111111-1111-4111-8111-111111111111", "owner-a", "owner", "active"),
            ("22222222-2222-4222-8222-222222222222", "owner-b", "owner", "active"),
        ]
        assert connection.execute(text("""
            SELECT count(*) FROM commerce_business_audit_events
            WHERE event_type='legacy_merchant_backfill' AND actor_user_id='system:migration'
        """)).scalar_one() == 2
        with pytest.raises(IntegrityError):
            connection.execute(text("""
                UPDATE commerce_business_audit_events SET actor_user_id='tampered'
                WHERE id='legacy-merchant-backfill:11111111-1111-4111-8111-111111111111'
            """))
    engine.dispose()


def test_typed_account_tables_reject_wrong_organization_types_and_audit_delete():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE commerce_merchants (
                id VARCHAR(36) PRIMARY KEY, owner_user_id VARCHAR(128) NOT NULL,
                legal_name VARCHAR(180) NOT NULL, country_code VARCHAR(2) NOT NULL,
                state VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL
            )
        """))
        connection.execute(text("""
            INSERT INTO commerce_merchants
                (id, owner_user_id, legal_name, country_code, state, created_at)
            VALUES ('33333333-3333-4333-8333-333333333333', 'owner-c', 'Merchant Ltd', 'KE', 'approved', '2026-12-03')
        """))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO commerce_brand_accounts (organization_id, brand_name, home_country_code)
                VALUES ('33333333-3333-4333-8333-333333333333', 'Not a brand', 'KE')
            """))
        connection.execute(text("""
            INSERT INTO commerce_business_organizations
                (id, organization_type, legal_name, jurisdiction_code, verification_status, lifecycle_state)
            VALUES ('55555555-5555-4555-8555-555555555555', 'brand', 'Verified Brand Ltd', 'KE', 'verified', 'active')
        """))
        connection.execute(text("""
            INSERT INTO commerce_brand_accounts (organization_id, brand_name, home_country_code)
            VALUES ('55555555-5555-4555-8555-555555555555', 'Verified Brand', 'KE')
        """))
        with pytest.raises(IntegrityError):
            connection.execute(text("""
                UPDATE commerce_business_organizations SET organization_type='merchant'
                WHERE id='55555555-5555-4555-8555-555555555555'
            """))
        with pytest.raises(IntegrityError):
            connection.execute(text("""
                DELETE FROM commerce_business_audit_events
                WHERE id='legacy-merchant-backfill:33333333-3333-4333-8333-333333333333'
            """))
    engine.dispose()


def test_downgrade_refuses_to_discard_real_tenant_records():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE commerce_merchants (
                id VARCHAR(36) PRIMARY KEY, owner_user_id VARCHAR(128) NOT NULL,
                legal_name VARCHAR(180) NOT NULL, country_code VARCHAR(2) NOT NULL,
                state VARCHAR(16) NOT NULL, created_at DATETIME NOT NULL
            )
        """))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        connection.execute(text("""
            INSERT INTO commerce_business_organizations
                (id, organization_type, legal_name, jurisdiction_code, verification_status, lifecycle_state)
            VALUES ('44444444-4444-4444-8444-444444444444', 'brand', 'Brand Ltd', 'KE', 'pending', 'pending')
        """))
        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(RuntimeError, match="data-preserving rollback plan"):
                MIGRATION.downgrade()
    engine.dispose()
