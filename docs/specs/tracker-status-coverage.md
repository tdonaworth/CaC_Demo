# `ksi.py tracker-status` shows policy and CI coverage

Status: Approved

Depends on: `ksi-evidence-ci`. Code-review finding 8.

## Why
The tracker now has `checks:` and `policy:` can be a list, but `ksi.py
tracker-status` knows nothing about either. Someone browsing coverage can't see
which KSIs have Rego enforcement or CI evidence, and `evidence.py` and `ksi.py`
read the same file with different rules (a non-mapping entry crashes
`tracker-status`).

## Behavior
`ksi.py tracker-status` keeps its current output, then adds:
- `Policy-backed: N` (KSIs with one or more `policy:` paths) and
  `With CI checks: N`;
- a `CI evidence:` section, one line per KSI that has `checks:`:
  `KSI-SVC-SIN  in_progress  checks: opa-test-20x, tracker-drift  policy:
  policy/fedramp_20x/app_config.rego` (several policies comma-separated).

A malformed entry (not a mapping, or bad `policy:` / `checks:` type) doesn't
crash; it's listed under `Malformed entries (run evidence.py drift):`.

## Out of scope
- Showing CI outcomes (that's the evidence report's job).

## Approach
- Move `entry_policies` and `entry_checks` from `evidence.py` to `common.py`,
  and use them in both tools, so there's one reading of the tracker schema.
- Risk: none; read-only CLI.

## Acceptance criteria
- [ ] On the real repo, `uv run python compliance-20x/tools/ksi.py
      tracker-status` shows `Policy-backed: 4`, `With CI checks: 7`, and 7
      `CI evidence` lines (run it).
- [ ] Test (temp-dir tracker via `--root` or a monkeypatched path): a
      `policy:` list prints comma-separated; a non-mapping entry is listed as
      malformed with no traceback.
- [ ] `evidence.py` tests still pass after the helper move; harness check
      passes.

## Slices
- [ ] 1. Helpers into `common.py`, new tracker-status output, tests.

## Open questions
None.
