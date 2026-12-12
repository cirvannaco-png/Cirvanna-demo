-- Least-privilege database group for the private Asset Service.
-- A deployment-specific LOGIN principal must be created separately after security approval.
BEGIN;

DO $asset_service_role$
BEGIN
    CREATE ROLE asset_service_service NOLOGIN;
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$asset_service_role$;

DO $asset_service_role$
BEGIN
    CREATE ROLE asset_service_app NOLOGIN;
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$asset_service_role$;

-- Normalize a pre-existing role to a non-login, non-privileged group role.
ALTER ROLE asset_service_service NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS;
ALTER ROLE asset_service_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS;
GRANT asset_service_service TO asset_service_app WITH ADMIN FALSE, INHERIT TRUE, SET TRUE;

GRANT USAGE ON SCHEMA public TO asset_service_service;
-- Supabase's service_role bypasses RLS. It must not retain a direct path to private
-- asset metadata; only the dedicated non-login service group receives table access.
REVOKE ALL ON TABLE public.asset_objects FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.asset_objects TO asset_service_service;

ALTER TABLE public.asset_objects ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS asset_service_private_all ON public.asset_objects;
CREATE POLICY asset_service_private_all
    ON public.asset_objects
    FOR ALL
    TO asset_service_service
    USING (true)
    WITH CHECK (true);

COMMIT;
