-- Persist independent photographed-person rights holds without conflating them
-- with permanent consent revocation or physical deletion.
BEGIN;

ALTER TABLE public.asset_objects
    DROP CONSTRAINT IF EXISTS asset_objects_status_check;

ALTER TABLE public.asset_objects
    ADD CONSTRAINT asset_objects_status_check
    CHECK (status IN ('active', 'quarantined', 'deleted'));

CREATE TABLE IF NOT EXISTS public.asset_quarantine_holds (
    asset_id varchar(36) NOT NULL REFERENCES public.asset_objects(asset_id) ON DELETE CASCADE,
    request_id varchar(36) NOT NULL,
    reason_code varchar(32) NOT NULL
        CHECK (reason_code IN ('unmasked_face', 'possible_minor', 'nonconsensual')),
    created_at timestamptz NOT NULL DEFAULT now(),
    released_at timestamptz,
    resolution_code varchar(64),
    PRIMARY KEY (asset_id, request_id),
    CHECK (released_at IS NULL OR resolution_code IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS ix_asset_quarantine_holds_active
    ON public.asset_quarantine_holds(asset_id, released_at);

CREATE INDEX IF NOT EXISTS ix_asset_quarantine_holds_request
    ON public.asset_quarantine_holds(request_id);

-- The runtime role is created by migration 0005; keep the new table inside the
-- same least-privilege boundary rather than inheriting Supabase service_role.
ALTER TABLE public.asset_quarantine_holds ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.asset_quarantine_holds FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA public TO asset_service_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.asset_quarantine_holds TO asset_service_service;
DROP POLICY IF EXISTS asset_service_quarantine_holds_private_all ON public.asset_quarantine_holds;
CREATE POLICY asset_service_quarantine_holds_private_all
    ON public.asset_quarantine_holds
    FOR ALL
    TO asset_service_service
    USING (true)
    WITH CHECK (true);

-- The Asset Service must read only its own bucket's versioning state before
-- writes/deletes. This prevents DeleteObject + HEAD 404 from being mistaken for
-- permanent erasure when versioning is Enabled or Suspended.
DO $asset_bucket_check$
BEGIN
    IF (SELECT relrowsecurity FROM pg_class WHERE oid = 'storage.buckets'::regclass) IS NOT TRUE THEN
        RAISE EXCEPTION 'storage.buckets RLS must remain enabled for private bucket configuration access';
    END IF;
END $asset_bucket_check$;

GRANT USAGE ON SCHEMA storage TO asset_service_service;
GRANT SELECT ON TABLE storage.buckets TO asset_service_service;
DROP POLICY IF EXISTS asset_service_private_bucket_config_read ON storage.buckets;
CREATE POLICY asset_service_private_bucket_config_read
    ON storage.buckets
    FOR SELECT
    TO asset_service_service
    USING (id = 'cirvanna-private-assets');

COMMIT;
