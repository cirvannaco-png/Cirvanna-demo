# REL-10 Neon restore endpoint correction — 2026-12-22

**Disposition: code path corrected and regression coverage expanded; live PITR restore not yet executed. REL-10 remains IN_PROGRESS.**

## Provider evidence and root-cause finding

Read-only Neon operation history for staging project \`twilight-leaf-50209271\` shows that the 22 December investigation branch \`br-raspy-butterfly-bh586ohg\` has a completed \`create_branch\` operation (\`93c0d5b3-2695-4961-ae57-b81ce670e0dd\`) and a \`timeline_update_protected_config\` operation (\`0e354e10-d91f-47e4-af95-1d3b40402af1\`). There is no restore operation for that branch. The branch record reports \`parent_timestamp=2026-12-20T03:17:53Z\`, although the recorded target was \`2026-12-22T03:38:03Z\`.

The 17 December branch \`br-round-tooth-bhof5zcc\` likewise has a completed \`create_branch\` operation (\`de6b5811-36f2-4eed-991a-30c8742c4cf8\`) but no restore operation. Its provider-reported parent timestamp is \`2026-12-15T05:42:22Z\`, not the recorded requested target \`2026-12-17T04:45:00Z\`.

This isolates the implementation defect: the old script supplied \`parent_timestamp\` in the create-branch request and treated the resulting branch metadata as a completed PITR restore. Neon’s current API guide documents branch creation separately from the branch \`/restore\` endpoint; the restore endpoint accepts \`source_branch_id\` and \`source_timestamp\`. The previous code never called that endpoint.

Provider documentation:
- https://neon.com/docs/guides/branching-neon-api
- https://neon.com/docs/postgres/backup-restore/branch-restore

## Focused correction in PR #468

The existing PR branch now:
1. Requires an explicit UTC \`REL10_PITR_TIMESTAMP\`; no default \`now - 5 minutes\` target is accepted.
2. Enforces canonical \`YYYY-MM-DDTHH:MM:SSZ\` input and the existing six-hour Free history-window guard.
3. Creates a dedicated recovery branch from the source branch without compute.
4. Waits for branch readiness, then calls \`POST /projects/{project_id}/branches/{branch_id}/restore\` with the exact source branch and timestamp.
5. Waits for post-restore readiness and reads back the source parent, timestamp and LSN.
6. Fails closed unless the returned parent timestamp exactly matches the requested second and the returned LSN has a valid format.
7. Reuses the workflow-run branch on retry and reapplies the exact restore request; it does not create a second branch for the same run.

The shell contract test now asserts the create request has no fake \`parent_timestamp\` field, the restore request carries the exact \`source_timestamp\`, retries call restore without creating another branch, malformed/missing timestamps fail before provider traffic, and provider timestamp mismatch is rejected.

## Safety and current verification boundary

- No new Neon branch was created in this follow-up.
- No compute endpoint was started, no SQL was run, and no data or default branch was changed.
- The staging project remains on Neon Free with nine branch records against a ten-branch limit; no further branch is to be created until the restore operation and branch inventory are reconciled.
- The provider workflow remains manual-dispatch-only and requires the owner policy variable to be exactly \`true\`.
- No live PITR restore has yet been run through the corrected endpoint. The new code and mocked contract tests are not provider proof.
- REL-10 remains \`in_progress\`; \`verified_commit\` remains \`null\`.
- Independent review remains outstanding.

## Remaining REL-10 acceptance

1. Run the corrected manual workflow only after the owner policy variable and exact target are confirmed, then inspect the Neon restore operation record and final branch parent timestamp/LSN.
2. Compare schema and meaningful data integrity across all 11 databases and 82 base tables using approved populated staging data.
3. Prove isolated Render application recovery and readiness against the recovered branch.
4. Exercise restart, rollback, authenticated recovery/deletion, alert acknowledgement, traffic reversal and measure RPO/RTO.
5. Obtain independent recovery/security review.


## Exact-head code validation — 2026-12-22

On PR head \`f5769a0e41526e3e872a051557a34bb1cf9969b2\`:
- REL-10 provider-contract workflow run \`50987364857\`: **success**. Its provider \`staging-pitr\` job was **skipped** because the event was a pull request.
- Architecture validation run \`50987364856\`: **success**.
- Supabase LOGIN provisioning contract run \`50987364946\`: **success**.

These are exact-head code/contract checks. They do not establish a live Neon restore, application recovery, business-data integrity, measured RPO/RTO or independent review. No provider workflow dispatch was made.


## Asynchronous operation tracking and final exact-head checks

Neon documents that control-plane operations are asynchronous and exposes an operation ID in the restore response. The workflow now requires that operation ID, polls \`GET /projects/{project_id}/operations/{operation_id}\`, and proceeds only after \`finished\`. It fails closed on \`failed\`, \`cancelled\`, \`skipped\`, unknown states, HTTP errors or timeout. It then reads the branch again and verifies exact target timestamp and LSN.

On PR head \`0d8f860cdbdcd201e3abaa7bf676614410803f41\`:
- REL-10 provider-contract workflow run \`50987792494\`: **success**; the provider \`staging-pitr\` job was **skipped** because this was a pull-request event.
- Architecture validation run \`50987792473\`: **success**.
- Supabase LOGIN provisioning contract run \`50987792355\`: **success**.

All three exact-head code/contract checks passed. None is live provider restore or application-recovery evidence. No provider workflow dispatch was made.

Neon API references:
- https://neon.com/docs/reference/api/key-concepts (operation IDs and polling)
- https://neon.com/docs/postgres/backup-restore/branch-restore (restore request and source timestamp)


## Branch-cap-safe restore design — 2026-12-22

A further quota review found that Neon instant restore automatically preserves the pre-restore state in a backup branch. The Free staging project has nine of ten branch slots used. Creating a new recovery target and then restoring it would require two additional branch records and exceed the cap.

The workflow was corrected to reuse the existing dedicated target:
- Source root: \`br-empty-unit-bhpa7igy\` (\`main\`).
- Existing target: \`br-raspy-butterfly-bh586ohg\`, \`cirvanna-rel10-exact-pitr-check-2026-12-22-0338z\`.
- Read-only provider inspection confirms the target is ready, unprotected, has no children, and has no compute endpoint. It is a child of the source root.
- Current branch inventory: nine records; one slot remains.
- The script creates no new target branch. It validates source/target identity, parent, child count, protection and endpoint inventory before calling the restore API.
- Neon restore creates the automatic pre-restore backup branch. The script verifies that exactly one branch was added, the backup name matches the target's \`_old_\` naming pattern, and neither target nor backup has a compute endpoint. The expected branch count is nine before and ten after.
- The script refuses to run if the project is already at ten branches, if the target is protected/has children/has compute, if the restore operation fails, if the timestamp/LSN read-back differs, or if the automatic backup is missing.

The target branch will be overwritten by the staging restore; Neon preserves its previous contents in the automatic backup branch. No restore has been dispatched yet.

On PR head \`55625a135563994d8137909ec169d8f4a871ea30\`:
- REL-10 contract run \`50989109156\`: **success**.
- Architecture validation run \`50989109164\`: **success**.
- Supabase LOGIN provisioning run \`50989109153\`: **success**.
- Provider staging job was skipped because this was a pull-request event.

Time Travel Assist was not run. Neon documents that it creates a temporary 0.50-CU compute endpoint and contributes to usage; no zero-cost quota confirmation was available. It remains optional pre-restore validation, not claimed evidence.

Neon restore and Time Travel references:
- https://neon.com/docs/postgres/backup-restore/branch-restore
- https://neon.com/docs/postgres/backup-restore/time-travel-assist


## Current PR validation refresh — 2026-12-22

On current PR head \`d2784b993fc3f81e5129f135e9797a5791d199a4\`:
- REL-10 contract run \`50989312779\`: **success**.
- Architecture validation run \`50989312858\`: **success**.
- Supabase LOGIN provisioning run \`50989312802\`: **success**.
- The live \`staging-pitr\` job was **skipped** on the pull-request event.

The code is validated, but no live restore, backup-branch creation, data-integrity comparison, application recovery, RPO/RTO measurement or independent review is claimed. The existing target branch remains untouched and the project remains at nine of ten branch slots.
