"""Introduce typed business organizations and scoped memberships.

Revision ID: 20261217_0018
Revises: 20261130_0017
"""
from alembic import op
import sqlalchemy as sa

revision = "20261217_0018"
down_revision = "20261130_0017"
branch_labels = None
depends_on = None

AUDIT_TABLE = "commerce_business_audit_events"
AUDIT_FUNCTION = "commerce_business_audit_events_reject_mutation"


def upgrade() -> None:
    op.create_table(
        "commerce_business_organizations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_type", sa.String(16), nullable=False),
        sa.Column("legal_name", sa.String(180), nullable=False),
        sa.Column("jurisdiction_code", sa.String(2), nullable=False),
        sa.Column("verification_status", sa.String(16), nullable=False),
        sa.Column("lifecycle_state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("organization_type IN ('brand','distributor','merchant')", name="ck_business_org_type"),
        sa.CheckConstraint("verification_status IN ('pending','verified','rejected','suspended')", name="ck_business_org_verification"),
        sa.CheckConstraint("lifecycle_state IN ('pending','active','suspended','closed')", name="ck_business_org_lifecycle"),
        sa.CheckConstraint("length(jurisdiction_code) = 2 AND jurisdiction_code = upper(jurisdiction_code)", name="ck_business_org_jurisdiction"),
    )
    op.create_index("ix_commerce_business_organizations_organization_type", "commerce_business_organizations", ["organization_type"])
    op.create_index("ix_commerce_business_organizations_verification_status", "commerce_business_organizations", ["verification_status"])
    op.create_index("ix_commerce_business_organizations_lifecycle_state", "commerce_business_organizations", ["lifecycle_state"])

    op.create_table(
        "commerce_business_memberships",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("subject_user_id", sa.String(128), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("invited_by_user_id", sa.String(128)),
        sa.Column("granted_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "subject_user_id", name="uq_business_membership_subject"),
        sa.CheckConstraint("role IN ('owner','admin','operator','finance','viewer')", name="ck_business_membership_role"),
        sa.CheckConstraint("status IN ('invited','active','revoked')", name="ck_business_membership_status"),
        sa.CheckConstraint("(status <> 'active' OR granted_at IS NOT NULL) AND (status <> 'revoked' OR revoked_at IS NOT NULL) AND (status = 'revoked' OR revoked_at IS NULL)", name="ck_business_membership_timestamps"),
    )
    op.create_index("ix_commerce_business_memberships_organization_id", "commerce_business_memberships", ["organization_id"])
    op.create_index("ix_commerce_business_memberships_subject_user_id", "commerce_business_memberships", ["subject_user_id"])
    op.create_index("ix_commerce_business_memberships_status", "commerce_business_memberships", ["status"])
    op.create_index("ix_business_membership_subject_status", "commerce_business_memberships", ["subject_user_id", "status"])

    op.create_table(
        "commerce_brand_accounts",
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("brand_name", sa.String(120), nullable=False),
        sa.Column("home_country_code", sa.String(2), nullable=False),
        sa.Column("ownership_evidence_digest", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("length(home_country_code) = 2 AND home_country_code = upper(home_country_code)", name="ck_brand_account_home_country"),
    )
    op.create_table(
        "commerce_distributor_accounts",
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("operating_name", sa.String(120), nullable=False),
        sa.Column("service_profile", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "commerce_brand_distribution_authorizations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("brand_organization_id", sa.String(36), sa.ForeignKey("commerce_brand_accounts.organization_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("distributor_organization_id", sa.String(36), sa.ForeignKey("commerce_distributor_accounts.organization_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("territory_country_code", sa.String(2), nullable=False),
        sa.Column("channel", sa.String(40), nullable=False),
        sa.Column("product_scope", sa.JSON(), nullable=False),
        sa.Column("sku_scope", sa.JSON(), nullable=False),
        sa.Column("contract_reference_digest", sa.String(64), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("approved_by_user_id", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("brand_organization_id", "distributor_organization_id", "territory_country_code", "channel", name="uq_brand_distributor_scope"),
        sa.CheckConstraint("status IN ('pending','active','suspended','expired','revoked')", name="ck_brand_distribution_status"),
        sa.CheckConstraint("expires_at > effective_at", name="ck_brand_distribution_window"),
        sa.CheckConstraint("length(territory_country_code) = 2 AND territory_country_code = upper(territory_country_code)", name="ck_brand_distribution_territory"),
        sa.CheckConstraint("length(contract_reference_digest) = 64", name="ck_brand_distribution_contract_digest"),
        sa.CheckConstraint("status <> 'active' OR approved_by_user_id IS NOT NULL", name="ck_brand_distribution_approval"),
    )
    op.create_index("ix_commerce_brand_distribution_authorizations_brand_organization_id", "commerce_brand_distribution_authorizations", ["brand_organization_id"])
    op.create_index("ix_commerce_brand_distribution_authorizations_distributor_organization_id", "commerce_brand_distribution_authorizations", ["distributor_organization_id"])
    op.create_index("ix_commerce_brand_distribution_authorizations_status", "commerce_brand_distribution_authorizations", ["status"])
    op.create_index("ix_brand_distribution_active_scope", "commerce_brand_distribution_authorizations", ["brand_organization_id", "territory_country_code", "status"])

    op.create_table(
        AUDIT_TABLE,
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("commerce_business_organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_user_id", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("subject_reference", sa.String(128)),
        sa.Column("evidence_digest", sa.String(64)),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("event_type IN ('organization_created','membership_invited','membership_granted','membership_revoked','verification_decided','distribution_authorized','distribution_revoked','legacy_merchant_backfill')", name="ck_business_audit_event_type"),
    )
    op.create_index("ix_commerce_business_audit_events_organization_id", AUDIT_TABLE, ["organization_id"])
    op.create_index("ix_business_audit_org_created", AUDIT_TABLE, ["organization_id", "created_at"])

    # Deterministic one-to-one migration only: existing merchant ownership is
    # already unique and authoritative. No brand/distributor status is inferred.
    op.execute(sa.text("""
        INSERT INTO commerce_business_organizations
            (id, organization_type, legal_name, jurisdiction_code, verification_status, lifecycle_state)
        SELECT id, 'merchant', legal_name, country_code,
            CASE state WHEN 'approved' THEN 'verified' WHEN 'rejected' THEN 'rejected'
                WHEN 'suspended' THEN 'suspended' ELSE 'pending' END,
            CASE state WHEN 'approved' THEN 'active' WHEN 'suspended' THEN 'suspended'
                ELSE 'pending' END
        FROM commerce_merchants
    """))
    op.execute(sa.text("""
        INSERT INTO commerce_business_memberships
            (id, organization_id, subject_user_id, role, status, granted_at)
        SELECT 'merchant-owner:' || id, id, owner_user_id, 'owner', 'active', created_at
        FROM commerce_merchants
    """))
    op.execute(sa.text("""
        INSERT INTO commerce_business_audit_events
            (id, organization_id, actor_user_id, event_type, subject_reference, details)
        SELECT 'legacy-merchant-backfill:' || id, id, 'system:migration',
            'legacy_merchant_backfill', id,
            '{"source":"commerce_merchants","ownership":"existing_unique_owner_user_id"}'
        FROM commerce_merchants
    """))

    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION commerce_business_account_type_guard()
            RETURNS trigger LANGUAGE plpgsql AS $$
            DECLARE actual_type text;
            BEGIN
                SELECT organization_type INTO actual_type
                FROM commerce_business_organizations WHERE id = NEW.organization_id;
                IF actual_type IS DISTINCT FROM TG_ARGV[0] THEN
                    RAISE EXCEPTION 'business account organization type mismatch'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END;
            $$;
        """)
        op.execute("""
            CREATE OR REPLACE FUNCTION commerce_business_organization_type_guard()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF EXISTS (SELECT 1 FROM commerce_brand_accounts WHERE organization_id=OLD.id)
                    AND NEW.organization_type <> 'brand' THEN
                    RAISE EXCEPTION 'brand organization type is immutable while brand account exists'
                        USING ERRCODE = '23514';
                END IF;
                IF EXISTS (SELECT 1 FROM commerce_distributor_accounts WHERE organization_id=OLD.id)
                    AND NEW.organization_type <> 'distributor' THEN
                    RAISE EXCEPTION 'distributor organization type is immutable while distributor account exists'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END;
            $$;
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_business_organization_type
            BEFORE UPDATE OF organization_type ON commerce_business_organizations
            FOR EACH ROW EXECUTE FUNCTION commerce_business_organization_type_guard()
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_brand_account_type
            BEFORE INSERT OR UPDATE ON commerce_brand_accounts
            FOR EACH ROW EXECUTE FUNCTION commerce_business_account_type_guard('brand')
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_distributor_account_type
            BEFORE INSERT OR UPDATE ON commerce_distributor_accounts
            FOR EACH ROW EXECUTE FUNCTION commerce_business_account_type_guard('distributor')
        """)
        op.execute(f"""
            CREATE OR REPLACE FUNCTION {AUDIT_FUNCTION}()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'commerce_business_audit_events is append-only'
                    USING ERRCODE = '55000';
                RETURN NULL;
            END;
            $$;
        """)
        op.execute(f"""
            CREATE TRIGGER trg_commerce_business_audit_no_update_delete
            BEFORE UPDATE OR DELETE ON {AUDIT_TABLE}
            FOR EACH ROW EXECUTE FUNCTION {AUDIT_FUNCTION}()
        """)
        op.execute(f"""
            CREATE TRIGGER trg_commerce_business_audit_no_truncate
            BEFORE TRUNCATE ON {AUDIT_TABLE}
            FOR EACH STATEMENT EXECUTE FUNCTION {AUDIT_FUNCTION}()
        """)
    elif dialect == "sqlite":
        op.execute("""
            CREATE TRIGGER trg_commerce_business_organization_type
            BEFORE UPDATE OF organization_type ON commerce_business_organizations
            WHEN (EXISTS (SELECT 1 FROM commerce_brand_accounts WHERE organization_id=OLD.id) AND NEW.organization_type <> 'brand')
              OR (EXISTS (SELECT 1 FROM commerce_distributor_accounts WHERE organization_id=OLD.id) AND NEW.organization_type <> 'distributor')
            BEGIN SELECT RAISE(ABORT, 'business organization type is bound to its account type'); END
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_brand_account_type_insert
            BEFORE INSERT ON commerce_brand_accounts
            WHEN (SELECT organization_type FROM commerce_business_organizations WHERE id=NEW.organization_id) <> 'brand'
            BEGIN SELECT RAISE(ABORT, 'brand account requires brand organization'); END
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_brand_account_type_update
            BEFORE UPDATE OF organization_id ON commerce_brand_accounts
            WHEN (SELECT organization_type FROM commerce_business_organizations WHERE id=NEW.organization_id) <> 'brand'
            BEGIN SELECT RAISE(ABORT, 'brand account requires brand organization'); END
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_distributor_account_type_insert
            BEFORE INSERT ON commerce_distributor_accounts
            WHEN (SELECT organization_type FROM commerce_business_organizations WHERE id=NEW.organization_id) <> 'distributor'
            BEGIN SELECT RAISE(ABORT, 'distributor account requires distributor organization'); END
        """)
        op.execute("""
            CREATE TRIGGER trg_commerce_distributor_account_type_update
            BEFORE UPDATE OF organization_id ON commerce_distributor_accounts
            WHEN (SELECT organization_type FROM commerce_business_organizations WHERE id=NEW.organization_id) <> 'distributor'
            BEGIN SELECT RAISE(ABORT, 'distributor account requires distributor organization'); END
        """)
        op.execute(f"""
            CREATE TRIGGER trg_commerce_business_audit_no_update
            BEFORE UPDATE ON {AUDIT_TABLE}
            BEGIN SELECT RAISE(ABORT, '{AUDIT_TABLE} is append-only'); END
        """)
        op.execute(f"""
            CREATE TRIGGER trg_commerce_business_audit_no_delete
            BEFORE DELETE ON {AUDIT_TABLE}
            BEGIN SELECT RAISE(ABORT, '{AUDIT_TABLE} is append-only'); END
        """)
    else:
        raise RuntimeError(f"Unsupported database dialect for business audit immutability: {dialect}")


def downgrade() -> None:
    bind = op.get_bind()
    non_merchant = bind.execute(sa.text("""
        SELECT count(*) FROM commerce_business_organizations o
        LEFT JOIN commerce_merchants m ON m.id=o.id
        WHERE o.organization_type <> 'merchant' OR m.id IS NULL
           OR o.legal_name <> m.legal_name OR o.jurisdiction_code <> m.country_code
           OR o.verification_status <> CASE m.state
                WHEN 'approved' THEN 'verified' WHEN 'rejected' THEN 'rejected'
                WHEN 'suspended' THEN 'suspended' ELSE 'pending' END
           OR o.lifecycle_state <> CASE m.state
                WHEN 'approved' THEN 'active' WHEN 'suspended' THEN 'suspended'
                ELSE 'pending' END
    """)).scalar_one()
    non_backfill_memberships = bind.execute(sa.text("""
        SELECT count(*) FROM commerce_business_memberships bm
        LEFT JOIN commerce_business_organizations o ON o.id=bm.organization_id
        LEFT JOIN commerce_merchants m ON m.id=o.id
        WHERE o.id IS NULL OR m.id IS NULL
           OR bm.id <> 'merchant-owner:' || o.id
           OR bm.subject_user_id <> m.owner_user_id
           OR bm.role <> 'owner' OR bm.status <> 'active'
    """)).scalar_one()
    non_backfill_events = bind.execute(sa.text("""
        SELECT count(*) FROM commerce_business_audit_events
        WHERE event_type <> 'legacy_merchant_backfill'
    """)).scalar_one()
    if non_merchant or non_backfill_memberships or non_backfill_events:
        raise RuntimeError(
            "Business tenant data exists beyond deterministic merchant backfill; "
            "take a verified snapshot and obtain a reviewed data-preserving rollback plan."
        )
    dialect = bind.dialect.name
    if dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_business_organization_type ON commerce_business_organizations")
        op.execute("DROP FUNCTION IF EXISTS commerce_business_organization_type_guard()")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_brand_account_type ON commerce_brand_accounts")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_distributor_account_type ON commerce_distributor_accounts")
        op.execute("DROP FUNCTION IF EXISTS commerce_business_account_type_guard()")
        op.execute(f"DROP TRIGGER IF EXISTS trg_commerce_business_audit_no_truncate ON {AUDIT_TABLE}")
        op.execute(f"DROP TRIGGER IF EXISTS trg_commerce_business_audit_no_update_delete ON {AUDIT_TABLE}")
        op.execute(f"DROP FUNCTION IF EXISTS {AUDIT_FUNCTION}()")
    elif dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_business_organization_type")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_brand_account_type_insert")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_brand_account_type_update")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_distributor_account_type_insert")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_distributor_account_type_update")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_business_audit_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_commerce_business_audit_no_delete")
    else:
        raise RuntimeError(f"Unsupported database dialect for business audit immutability: {dialect}")
    op.drop_index("ix_business_audit_org_created", table_name=AUDIT_TABLE)
    op.drop_index("ix_commerce_business_audit_events_organization_id", table_name=AUDIT_TABLE)
    op.drop_table(AUDIT_TABLE)
    op.drop_index("ix_brand_distribution_active_scope", table_name="commerce_brand_distribution_authorizations")
    op.drop_index("ix_commerce_brand_distribution_authorizations_status", table_name="commerce_brand_distribution_authorizations")
    op.drop_index("ix_commerce_brand_distribution_authorizations_distributor_organization_id", table_name="commerce_brand_distribution_authorizations")
    op.drop_index("ix_commerce_brand_distribution_authorizations_brand_organization_id", table_name="commerce_brand_distribution_authorizations")
    op.drop_table("commerce_brand_distribution_authorizations")
    op.drop_table("commerce_distributor_accounts")
    op.drop_table("commerce_brand_accounts")
    op.drop_index("ix_business_membership_subject_status", table_name="commerce_business_memberships")
    op.drop_index("ix_commerce_business_memberships_status", table_name="commerce_business_memberships")
    op.drop_index("ix_commerce_business_memberships_subject_user_id", table_name="commerce_business_memberships")
    op.drop_index("ix_commerce_business_memberships_organization_id", table_name="commerce_business_memberships")
    op.drop_table("commerce_business_memberships")
    op.drop_index("ix_commerce_business_organizations_lifecycle_state", table_name="commerce_business_organizations")
    op.drop_index("ix_commerce_business_organizations_verification_status", table_name="commerce_business_organizations")
    op.drop_index("ix_commerce_business_organizations_organization_type", table_name="commerce_business_organizations")
    op.drop_table("commerce_business_organizations")
