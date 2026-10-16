# Configuration Change Policy

This policy is normative for every ModelBridge component that modifies a user's
platform configuration. It is enforced by `core/transactions.py` (Phase 2);
it also binds adapters and reviewers.

## The transaction

Every configuration-changing operation executes these steps in order. The
`OperationPhase` enum in `contracts/operation_v1.py` names them.

1. **Detect** the target platform (`detect()`).
2. **Read** the existing configuration (`inspect_configuration()`).
3. **Validate** the existing configuration where possible.
4. **Plan** the change in memory (`plan_configuration`); nothing is written.
5. **Validate** the proposed configuration (in-memory parse; `validate_configuration`).
6. **Preview** the exact change for the user (redacted, human-readable).
7. **Explain** effects on provider, model, endpoint, and authentication.
8. **Approve**: obtain explicit user confirmation.
9. **Backup** the original file(s) with SHA-256 fingerprint before touching them.
10. **Apply** the smallest possible change using atomic replacement.
11. **Validate** the resulting file (parse + expected values).
12. **Verify** the connection at the highest depth the platform supports.
13. **Record** a redacted audit event.
14. On verification failure: **roll back** to the backup.
15. **Verify the rollback** and report its outcome.

## Invariants

- **Dry-run by default.** New or uncertain operations default to preview-only.
  `--dry-run` must be available for every changing command.
- **Blast radius is bounded.** Only paths listed in `ConfigurationPlan.affected_paths`
  may be written. Unrelated settings, ordering and formatting are preserved
  where the parser allows; when it does not (for example JSON reformatting),
  the preview must say so explicitly.
- **Atomicity.** Writes go to a temporary file in the same directory followed by
  `os.replace`. A reader must never observe a half-written configuration.
- **Concurrency.** The file hash captured at plan time is re-checked
  immediately before apply. A mismatch aborts with no write.
- **Verification honesty.** A successful write is not success. Success requires
  post-write validation plus verification. `STATIC` verification depth may not
  be reported as proof that the platform can use the model.
- **Additional approval** is required for plans with `is_destructive=True`
  (removing existing provider entries, overwriting files that do not parse,
  any operation that cannot be reversed by restoring a backup).
- **No silent retries.** Non-idempotent operations are never retried
  automatically; the user decides.
- **Backups are sacred.** Never deleted without an explicit user command; each
  backup records source path, backup path, SHA-256, size and timestamp.
  Retention is user-visible.

## Failure handling

| Failure point | Required behaviour |
| --- | --- |
| Detection/inspection fails | Report and stop; write nothing |
| Plan or validation fails | Report the validation errors; write nothing |
| User declines | Outcome `cancelled` at phase `approval`; write nothing |
| Backup creation fails | Abort before any write |
| Apply fails mid-transaction | Restore from the just-created backup if the file was touched |
| Post-write validation fails | Roll back, verify rollback, report |
| Verification fails | Roll back, verify rollback, report |
| Rollback fails | Outcome `failure`, `rollback_attempted=true`, `rollback_succeeded=false`, `user_action_required=true` with exact manual recovery steps and backup location |

Every outcome records which phase was reached, so partial progress is
diagnosable even when rollback itself fails.

## Audit record

Meaningful operations append one redacted JSON Line to
`<data_dir>/audit/operations.jsonl` containing: operation id, timestamp,
operation type, provider/platform/model ids, approval decision, backup
reference, verification outcome, rollback outcome, and a redacted error
category. Never recorded: API keys, passwords, bearer tokens, private keys,
raw authorization headers, secret-bearing URLs, full prompts, or unrelated user
data. The writer (Phase 2) never deletes records; retention is user-visible
(the file is plain JSONL).

## Manual steps

When something cannot be automated safely (an undocumented config location, an
editors-only setting, a platform without a stable config format), the plan
explains the exact manual steps and the operation reports
`user_action_required=true` instead of attempting a risky workaround.
