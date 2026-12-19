# Evidence report survives broken input

Status: Approved

Depends on: `ksi-evidence-ci` (branch `ksi-evidence-ci`). Code-review finding 1.

## Why
`evidence.py report` must leave evidence on every run, but it crashes with a
traceback (and writes no `ksi-evidence.json`) when `ksi-tracker.yaml` or the
dataset JSON is unreadable. Those broken commits are exactly the runs that most
need a record, and the upload step then fails on the missing file. `drift`
crashes the same way.

## Behavior
- Broken input means: the tracker or dataset is not valid YAML/JSON, is
  missing, or has the wrong top-level shape (tracker not a mapping; dataset not
  a mapping, or its `info` not a mapping).
- `report` still writes `ksi-evidence.json` and the summary. The JSON keeps the
  run-level fields (SHA, run URL, timestamp, `check_results`), sets
  `dataset_version` to `null` if the dataset is broken, `ksis` to `{}` if the
  tracker is broken, and adds `"error": "<file>: <reason>"` (a list if both are
  broken). The summary shows the error in place of the table. Then `report`
  exits 1, so the step shows red. Without broken input, the JSON has no `error`
  key.
- `drift` prints `error: <file>: <reason>` to stderr and exits 1. No traceback.
- A broken `--result` argument still exits 1 without writing anything (as
  today). That is a CI wiring bug, not a broken input.

## Out of scope
- Partial recovery (reading the well-formed tracker entries out of a broken file).

## Approach
- `tools/common.py`: add a `LoadError` and make `load_dataset` / `load_tracker`
  raise it (with file and reason) on parse or shape errors. `ksi.py` and
  `frr.py` catch it and print a one-line error.
- `evidence.py`: `build_report` catches `LoadError` per file and fills in
  `error`. `cmd_report` returns 1 after writing. `cmd_drift` catches it.
- Update `docs/specs/ksi-evidence-ci.md` Behavior and `compliance-20x/README.md`
  to mention the `error` field.
- Risk: none beyond `ksi.py` / `frr.py` error output changing.

## Acceptance criteria
- [ ] Test: invalid YAML tracker → `report` exits 1, JSON exists with `error`
      naming `ksi-tracker.yaml`, `ksis == {}`, `check_results` filled in.
- [ ] Test: tracker whose top level is a list → same, with a shape reason.
- [ ] Test: invalid dataset JSON → `report` exits 1, `dataset_version` null,
      `ksis` still filled in, `error` names the dataset.
- [ ] Test: broken tracker → `drift` exits 1, stderr has `error:` and no
      `Traceback`.
- [ ] Healthy repo: report JSON has no `error` key (test), and the harness
      check passes.
- [ ] `ksi.py tracker-status` against a broken tracker prints one error line and
      exits 1 (run it by hand on a temp copy).

## Slices
- [ ] 1. `LoadError` in `common.py`, handled in `report`, `drift`, `ksi.py` and
      `frr.py`, with tests and doc updates.

## Open questions
None.
