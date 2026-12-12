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

COMMIT;
