## ponytail-review — commit 04e6a4a (ruff format on api/server.py, auth/service.py, integrations/github.py)

### What changed

Purely cosmetic formatting fixes applied by `ruff format` to three files on origin/main:

1. **`src/modelbridge/api/server.py`** — collapsed a 5-line multi-line boolean condition into a single line (no logic change).
2. **`src/modelbridge/auth/service.py`** — wrapped a long `signup` method signature across multiple lines (no logic change).
3. **`src/modelbridge/integrations/github.py`** — expanded inline dict literals into multi-line format per ruff style (70 insertions, 22 deletions, all formatting only).

### Logic correctness

No logic changed. The diff is 100% whitespace/line-break rearrangement. `ruff format --check .` passes on all 331 files; `ruff check .` passes with zero errors.

### Safety

- No behavior change in CORS origin reflection, auth signup, or GitHub connector capabilities.
- No new imports, no removed imports, no altered conditionals, no changed return values.
- Tests were not modified (formatting only).
- The 3 files were already committed and pushed to origin/main; CI lint and type check both pass on main.

### Performance

Zero impact. Formatting-only changes do not affect runtime.

### Review verdict

**APPROVED — safe as-is.** No further changes needed. The commit resolves the CI "Lint and formatting" failure on main. Remaining CI issue (tests stalled at ~31%) is unrelated to this commit — it's a pre-existing pytest stall, not caused by formatting.
