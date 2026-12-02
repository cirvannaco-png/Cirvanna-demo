-- One-time, operator-run provisioning for the three Supabase staging service identities.
-- Run only against the verified Cirvanna staging project, using its owner connection.
-- Passwords are entered interactively by psql; never pass them as SQL, CLI args, or Git data.
\set ON_ERROR_STOP on

DO $provision$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname IN (
            'cirvanna_identity_learning_login',
            'cirvanna_twin_registry_login',
            'cirvanna_bff_auth_login'
        )
    ) THEN
        RAISE EXCEPTION
            'At least one Cirvanna LOGIN role already exists; stop and audit it instead of rotating credentials implicitly';
    END IF;

    EXECUTE 'CREATE ROLE cirvanna_identity_learning_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS';
    EXECUTE 'CREATE ROLE cirvanna_twin_registry_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS';
    EXECUTE 'CREATE ROLE cirvanna_bff_auth_login LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS';
END
$provision$;

GRANT identity_learning_app TO cirvanna_identity_learning_login;
GRANT twin_registry_app TO cirvanna_twin_registry_login;
GRANT cirvanna_bff_auth_app TO cirvanna_bff_auth_login;

-- psql prompts for each password without placing it in command history or SQL text.
\password cirvanna_identity_learning_login
\password cirvanna_twin_registry_login
\password cirvanna_bff_auth_login

-- Verify the resulting role attributes and inherited membership before exiting.
SELECT r.rolname, r.rolcanlogin, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
       r.rolreplication, r.rolbypassrls,
       pg_has_role(r.rolname, g.rolname, 'MEMBER') AS member_of_expected_group
FROM (VALUES
    ('cirvanna_identity_learning_login', 'identity_learning_app'),
    ('cirvanna_twin_registry_login', 'twin_registry_app'),
    ('cirvanna_bff_auth_login', 'cirvanna_bff_auth_app')
) AS expected(login_role, group_role)
JOIN pg_roles r ON r.rolname = expected.login_role
JOIN pg_roles g ON g.rolname = expected.group_role
ORDER BY r.rolname;
