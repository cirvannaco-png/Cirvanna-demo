-- One-time, operator-run provisioning for the three Supabase staging service identities.
-- Run only against the verified Cirvanna staging project, using its owner connection.
-- Passwords are entered interactively by psql; never pass them as SQL, CLI args, or Git data.
\set ON_ERROR_STOP on

DO $provision$
DECLARE
    expected record;
    app_role record;
    service_role record;
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname IN (
            'cirvanna_identity_learning_login',
            'cirvanna_twin_registry_login',
            'cirvanna_bff_auth_login',
            'cirvanna_asset_service_login'
        )
    ) THEN
        RAISE EXCEPTION
            'At least one Cirvanna LOGIN role already exists; stop and audit it instead of rotating credentials implicitly';
    END IF;

    -- Preflight every target group before creating any LOGIN principal. This
    -- keeps a missing or unsafe group from leaving a partially provisioned set.
    FOR expected IN
        SELECT * FROM (VALUES
            ('cirvanna_identity_learning_login', 'identity_learning_app', 'identity_learning_service'),
            ('cirvanna_twin_registry_login', 'twin_registry_app', 'twin_registry_service'),
            ('cirvanna_bff_auth_login', 'cirvanna_bff_auth_app', 'cirvanna_bff_auth'),
            ('cirvanna_asset_service_login', 'asset_service_app', 'asset_service_service')
        ) AS v(login_role, app_role, service_role)
    LOOP
        SELECT * INTO app_role FROM pg_roles WHERE rolname = expected.app_role;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Required application group role is missing: %', expected.app_role;
        END IF;

        SELECT * INTO service_role FROM pg_roles WHERE rolname = expected.service_role;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Required service privilege role is missing: %', expected.service_role;
        END IF;

        IF app_role.rolcanlogin OR app_role.rolsuper OR app_role.rolcreatedb
           OR app_role.rolcreaterole OR app_role.rolreplication
           OR app_role.rolbypassrls OR NOT app_role.rolinherit THEN
            RAISE EXCEPTION 'Application group role is not a safe inherited NOLOGIN role: %',
                expected.app_role;
        END IF;

        IF service_role.rolcanlogin OR service_role.rolsuper OR service_role.rolcreatedb
           OR service_role.rolcreaterole OR service_role.rolreplication
           OR service_role.rolbypassrls OR NOT service_role.rolinherit THEN
            RAISE EXCEPTION 'Service privilege role is not a safe inherited NOLOGIN role: %',
                expected.service_role;
        END IF;

        IF NOT pg_has_role(expected.app_role, expected.service_role, 'MEMBER') THEN
            RAISE EXCEPTION 'Application group % is not a member of service group %',
                expected.app_role, expected.service_role;
        END IF;

        -- The app group must inherit exactly its named service group, and the
        -- service group must not inherit any broader role. Otherwise a new
        -- LOGIN could inherit privileges outside the reviewed service boundary.
        IF (
            SELECT count(*)
            FROM pg_auth_members membership
            WHERE membership.member = app_role.oid
        ) <> 1 OR NOT EXISTS (
            SELECT 1
            FROM pg_auth_members membership
            WHERE membership.member = app_role.oid
              AND membership.roleid = service_role.oid
              AND membership.inherit_option
              AND membership.set_option
              AND NOT membership.admin_option
        ) THEN
            RAISE EXCEPTION
                'Application group % must inherit only its expected service group %',
                expected.app_role, expected.service_role;
        END IF;

        IF EXISTS (
            SELECT 1
            FROM pg_auth_members membership
            WHERE membership.member = service_role.oid
        ) THEN
            RAISE EXCEPTION
                'Service privilege group % must not inherit another role',
                expected.service_role;
        END IF;
    END LOOP;

    -- Create principals and memberships in this same transaction. A failed
    -- CREATE/GRANT rolls back the entire set rather than leaving partial roles.
    FOR expected IN
        SELECT * FROM (VALUES
            ('cirvanna_identity_learning_login', 'identity_learning_app'),
            ('cirvanna_twin_registry_login', 'twin_registry_app'),
            ('cirvanna_bff_auth_login', 'cirvanna_bff_auth_app'),
            ('cirvanna_asset_service_login', 'asset_service_app')
        ) AS v(login_role, app_role)
    LOOP
        EXECUTE format(
            'CREATE ROLE %I NOLOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
            expected.login_role
        );
        EXECUTE format('GRANT %I TO %I WITH ADMIN FALSE, INHERIT TRUE, SET TRUE', expected.app_role, expected.login_role);
    END LOOP;
END
$provision$;

-- psql prompts for each password without placing it in command history or SQL text.
\password cirvanna_identity_learning_login
\password cirvanna_twin_registry_login
\password cirvanna_bff_auth_login
\password cirvanna_asset_service_login

-- Only after all three interactive password prompts succeed, enable LOGIN atomically.
-- If the operator is interrupted above, every created principal remains NOLOGIN.
BEGIN;
ALTER ROLE cirvanna_identity_learning_login LOGIN;
ALTER ROLE cirvanna_twin_registry_login LOGIN;
ALTER ROLE cirvanna_bff_auth_login LOGIN;
ALTER ROLE cirvanna_asset_service_login LOGIN;
COMMIT;

-- Fail closed if the resulting principals do not match the intended least-privilege
-- boundary. This runs against PostgreSQL catalogs after LOGIN activation.
DO $verify$
DECLARE
    expected record;
    login_role record;
    app_group record;
BEGIN
    FOR expected IN
        SELECT * FROM (VALUES
            ('cirvanna_identity_learning_login', 'identity_learning_app'),
            ('cirvanna_twin_registry_login', 'twin_registry_app'),
            ('cirvanna_bff_auth_login', 'cirvanna_bff_auth_app'),
            ('cirvanna_asset_service_login', 'asset_service_app')
        ) AS v(login_role, app_role)
    LOOP
        SELECT * INTO login_role FROM pg_roles WHERE rolname = expected.login_role;
        SELECT * INTO app_group FROM pg_roles WHERE rolname = expected.app_role;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Expected application group disappeared: %', expected.app_role;
        END IF;
        IF NOT login_role.rolcanlogin OR login_role.rolsuper OR login_role.rolcreatedb
           OR login_role.rolcreaterole OR login_role.rolreplication
           OR login_role.rolbypassrls OR NOT login_role.rolinherit THEN
            RAISE EXCEPTION 'Runtime LOGIN role has unsafe attributes: %', expected.login_role;
        END IF;
        IF (
            SELECT count(*) FROM pg_auth_members membership
            WHERE membership.member = login_role.oid
        ) <> 1 OR NOT EXISTS (
            SELECT 1 FROM pg_auth_members membership
            WHERE membership.member = login_role.oid
              AND membership.roleid = app_group.oid
              AND membership.inherit_option
              AND membership.set_option
              AND NOT membership.admin_option
        ) THEN
            RAISE EXCEPTION 'Runtime LOGIN role has unexpected membership: %', expected.login_role;
        END IF;
        IF EXISTS (
            SELECT 1 FROM pg_class relation
            WHERE relation.relowner = login_role.oid
              AND relation.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
        ) THEN
            RAISE EXCEPTION 'Runtime LOGIN role owns database objects: %', expected.login_role;
        END IF;
    END LOOP;
END
$verify$;

-- Verify the resulting role attributes and inherited membership before exiting.
SELECT r.rolname, r.rolcanlogin, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
       r.rolreplication, r.rolbypassrls,
       pg_has_role(r.rolname, g.rolname, 'MEMBER') AS member_of_expected_group,
       (SELECT count(*) FROM pg_auth_members membership
        WHERE membership.member = r.oid) AS direct_membership_count,
       (SELECT bool_and(NOT membership.admin_option
                        AND membership.inherit_option
                        AND membership.set_option)
        FROM pg_auth_members membership
        WHERE membership.member = r.oid) AS membership_options_safe
FROM (VALUES
    ('cirvanna_identity_learning_login', 'identity_learning_app'),
    ('cirvanna_twin_registry_login', 'twin_registry_app'),
    ('cirvanna_bff_auth_login', 'cirvanna_bff_auth_app'),
            ('cirvanna_asset_service_login', 'asset_service_app')
) AS expected(login_role, group_role)
JOIN pg_roles r ON r.rolname = expected.login_role
JOIN pg_roles g ON g.rolname = expected.group_role
ORDER BY r.rolname;
