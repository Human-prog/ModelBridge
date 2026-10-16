# ADR-0001: src layout, with contracts inside the package

- Status: accepted (2026-10-15)
- Context: Phase 0

## Context

The master architecture proposal shows two layout variants: a conceptual
structure with top-level `core/`, `providers/`, `platforms/`, `contracts/`
directories, and a repository layout with `src/modelbridge/...` plus a
top-level `contracts/` directory containing Python modules
(`provider_v1.py`, ...).

A top-level `contracts/` Python package cannot be installed as part of the
`modelbridge` distribution without either a second installable distribution or
`sys.path` manipulation, both of which add complexity before any external
consumer exists.

## Decision

1. The installable package lives under `src/modelbridge/` (src layout).
2. The versioned contract modules live inside the package at
   `src/modelbridge/contracts/`, keeping `import modelbridge.contracts...`
   working from an ordinary `pip install`.
3. The logical structure of the proposal is preserved: `core/`, `providers/`,
   `platforms/`, `security/` exist inside the package, each mapped 1:1 to the
   conceptual structure.

## Consequences

- One distribution, one import root, no path hacks; editable installs and CI
  work without special configuration beyond `mypy_path = "src, ."`.
- When an external consumer (for example the Workflow project) needs stable
  contract artifacts, we can export JSON Schemas or extract a
  `modelbridge-contracts` distribution at that point; the module names
  (`*_v1`) are already version-stable.
- Documentation and prompts that reference a top-level `contracts/` directory
  refer to the conceptual structure; the actual location is
  `src/modelbridge/contracts/` (recorded here to prevent confusion).
