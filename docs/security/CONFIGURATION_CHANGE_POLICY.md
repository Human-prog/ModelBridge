# Configuration Change Policy

This policy is normative for every ModelBridge component that modifies a user's
platform configuration. It is enforced by `core/transactions.py` (Phases 2-3);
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

## Recorded-backup restore (`rollback`)

Restoring an earlier state is itself a transaction and follows the same
sequence with the recorded backup as the change source:

1. Select a recorded backup from the audit log (only records with full
   integrity metadata - source path, backup path, SHA-256, size - are
   offered; older records without it are reported as not restorable instead
   of being guessed).
2. Verify the backup file against its recorded SHA-256 before anything else.
   A missing or mismatched backup aborts with no writes.
3. Show a preview with the backup metadata and the current file's SHA-256,
   and require explicit approval.
4. Snapshot the current state into a fresh safety backup (same rules as any
   backup). If the source file does not currently exist, the "missing" state
   itself is the recovery point.
5. Restore through the platform adapter using atomic replacement.
6. Re-read the file, compare against the recorded SHA-256, and report at
   `STATIC` verification depth: a restore is a configuration operation, and
   the live state was verified when the backed-up change was originally
   applied.
7. On any failure after the write started: roll back to the pre-restore
   snapshot, verify that rollback, and report which recovery artifact remains.

The audit event for the restore references the safety backup it created - the
user's recovery point. When the current file already matches the backup, the
operation succeeds as a no-op and writes nothing.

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
| Backup fails its integrity check before a restore | Abort with no writes; the backup is reported as unusable (never restored from memory or guesswork) |

Every outcome records which phase was reached, so partial progress is
diagnosable even when rollback itself fails.

## Audit record

Meaningful operations append one redacted JSON Line to
`<data_dir>/audit/operations.jsonl` containing: operation id, timestamp,
operation type, provider/platform/model ids, approval decision, backup
reference, verification outcome, rollback outcome, and a redacted error
category. Since Phase 3, an operation that created backups also records each
backup's SHA-256 and size - the values a later `rollback` verifies before
restoring. Never recorded: API keys, passwords, bearer tokens, private keys,
raw authorization headers, secret-bearing URLs, full prompts, or unrelated user
data. The writer never deletes records; retention is user-visible (the file is
plain JSONL).

## Manual steps

When something cannot be automated safely (an undocumented config location, an
editors-only setting, a platform without a stable config format), the plan
explains the exact manual steps and the operation reports
`user_action_required=true` instead of attempting a risky workaround.
