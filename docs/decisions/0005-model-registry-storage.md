# ADR-0005: Model registry storage and staleness semantics

- Status: accepted (2026-10-16)
- Context: Phase 4 (model discovery and capability registry)

## Context

Phase 4 introduces a durable registry of discovered models: what each provider
reported, when it was last confirmed, and how fresh that knowledge is. The
registry feeds per-model inspection now and routing/selection later. It must
be user-visible, strictly validated, dependency-free, and it must degrade
gracefully: a provider outage or a vanished model may not destroy knowledge,
and absence of capability data must never become an inferred fact.

## Decision

1. **Storage: one versioned JSON document** at `<config_dir>/models.json`,
   shaped by `ModelRegistryDocument` (`contracts/model_v1.py`,
   `schema_version = 1`), mirroring the profile store (decision 0004):
   atomic replacement, strict parse, corruption reported with the file path
   and the rebuild path ("move the file away and run
   `modelbridge models refresh`"). Duplicate `(provider_id, model_id)`
   entries are rejected at load and at save.
2. **Records carry provenance and recency**: verbatim `model_id`,
   `provider_id`, the discovered facts, `source` (which adapter and endpoint
   produced the facts), a SHA-256 `fingerprint` over the facts,
   `first_seen_at`, `last_seen_at`, and `stale` / `stale_reason`.
3. **Refresh semantics**: merge by `(provider_id, model_id)`.
   - new model -> add;
   - fingerprint changed -> update facts, confirm;
   - fingerprint unchanged -> only advance `last_seen_at`;
   - provider unreachable or listing failed -> mark that provider's records
     stale with the redacted reason; facts are never touched;
   - model no longer listed -> mark stale ("not listed ... during the
     refresh at ...").
   A refresh **never deletes** entries, and running it twice in a row
   produces no spurious adds or updates (incremental and idempotent).
4. **Identity facts are stable**: `first_seen_at` survives refreshes; a
   returning model clears `stale` and keeps its history.
5. **Capabilities stay tri-state.** The registry stores exactly the reported
   states; unreported capabilities read `UNKNOWN` and are never inferred
   either way.

## Alternatives considered

- **Cache-only (derived) storage under the cache directory** - rejected:
  `first_seen_at` history and staleness are knowledge, not disposable cache,
  and deleting the cache would silently lose them.
- **Per-provider files** - rejected for the same consistency reasons as in
  decision 0004; one atomically replaced document avoids partial states.
- **Deleting vanished models** - rejected: a temporarily renamed or removed
  model would lose its history, and the user could not tell "gone" from
  "provider offline".
- **Fingerprinting the whole document** - rejected: per-record fingerprints
  isolate changes to the model that actually changed, which is what makes the
  refresh report meaningful.

## Consequences

- `models refresh` output is reportable per provider (added / updated /
  unchanged / marked stale), and a total failure exits non-zero while writing
  nothing.
- Stale entries remain visible in `models stored` / `models show` with the
  reason; nothing disappears silently.
- The file is single-writer like the profile store: concurrent refreshes end
  with the later write winning (atomic replace, no lock).
- Breaking changes to the document shape follow the contract conventions: a
  `*_v2` module plus a decision record, keeping v1 importable.
