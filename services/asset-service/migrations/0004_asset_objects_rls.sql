-- Preserve the already-applied staging migration and establish RLS before
-- the dedicated Asset Service role/policy is installed by migration 0005.
BEGIN;
ALTER TABLE public.asset_objects ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.asset_objects FROM anon, authenticated;
COMMIT;
