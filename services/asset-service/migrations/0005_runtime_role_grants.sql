-- Dedicated, non-login privilege boundary for the private Asset Service.
-- A separately provisioned login principal must be granted membership in
-- asset_service_app and supplied through ASSET_DATABASE_URL. Never use
-- Supabase service_role as the runtime identity.
BEGIN;

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'asset_service_service') THEN
        CREATE ROLE asset_service_service
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT;
    ELSE
        ALTER ROLE asset_service_service
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'asset_service_app') THEN
        CREATE ROLE asset_service_app
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT;
    ELSE
        ALTER ROLE asset_service_app
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT;
    END IF;
END
$roles$;

GRANT asset_service_service TO asset_service_app WITH ADMIN FALSE, INHERIT TRUE, SET TRUE;

GRANT USAGE ON SCHEMA public TO asset_service_service;
REVOKE ALL ON TABLE public.asset_objects FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.asset_objects TO asset_service_service;

ALTER TABLE public.asset_objects ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS asset_service_asset_objects_private_all ON public.asset_objects;
CREATE POLICY asset_service_asset_objects_private_all
    ON public.asset_objects
    FOR ALL
    TO asset_service_service
    USING (true)
    WITH CHECK (true);

COMMIT;
