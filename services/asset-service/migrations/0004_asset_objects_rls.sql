-- Asset metadata is accessed only by the trusted Asset Service using its server-side
-- PostgreSQL connection. The table lives in the exposed public schema, so explicitly
-- deny Supabase client roles and enable RLS as defense in depth.
BEGIN;
ALTER TABLE public.asset_objects ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.asset_objects FROM anon, authenticated;
COMMIT;
