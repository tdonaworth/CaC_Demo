# KSI evidence in CI

Status: Done

## Why
KSI evidence in `compliance-20x/ksi-tracker.yaml` is written by hand, including
run URLs that someone pastes in. Nothing checks that the tracker matches the
Rego policies or what CI actually ran. FedRAMP 20x expects persistent,
machine-generated validation instead of point-in-time documents, so every CI run
should produce per-KSI evidence and fail when the tracker and the code disagree.

## Behavior
- **Drift gate.** Every push and PR runs a consistency check. CI fails and lists
  each problem when any of these is true:
  - a tracker `policy:` path does not exist;
  - a tracker entry names a policy file that does not tag that KSI in a
    `METADATA` `ksi:` line;
  - a non-test `.rego` file anywhere under `policy/fedramp_20x/` tags a KSI
    whose tracker entry does not name that file in `policy:`;
  - a `checks:` entry is not a known check ID;
  - a KSI with status `implemented` has no `checks:`;
  - a tracker entry is malformed: not a mapping, a `status:` other than
    `not_started` / `in_progress` / `implemented`, `checks:` that is not a
    list, or `policy:` that is not a path or a list of paths.

  `policy:` may be one path or a list of paths (a KSI can be enforced by more
  than one file). Paths are compared after normalization (`./a/../b` = `b`). A
  `ksi:` tag only counts inside a `# METADATA` comment block that sits directly
  on a rule, so a commented-out or deleted rule no longer counts as enforcement.
- **Evidence report.** Every run (pass or fail) uploads a `ksi-evidence`
  workflow artifact that holds `ksi-evidence.json`. The run's job summary shows a
  Markdown table with one row per KSI that has `checks:` or a status other than
  `not_started`. Report fields:
  - run-level: commit SHA, run URL, UTC timestamp, dataset version, and every
    check's outcome. The summary warns at the top when `tracker-drift` did not
    succeed, because the mapping itself is then in doubt;
  - per KSI: tracker status, each mapped check with its outcome
    (`success` / `failure` / `skipped` / `cancelled`), and a verdict:
    - `supported`: all mapped checks succeeded;
    - `contradicted`: the status is `in_progress` or `implemented` and a mapped
      check did not succeed;
    - `unchecked`: no checks are mapped;
    - `failing`: the status is `not_started` and a mapped check did not
      succeed.

  `cancelled` (GitHub's outcome for a step in a cancelled or timed-out run) is
  accepted so a cancelled run still leaves evidence.
- **Report only.** CI never edits `ksi-tracker.yaml`. Status stays a human
  decision.
- **Local runs.** Both commands run locally. Pass check outcomes as arguments,
  for example
  `uv run python compliance-20x/tools/evidence.py report --result app-tests=success ...`.
  Outside Actions, the run URL and SHA are `null`.

## Out of scope
- Writing status or evidence back into the tracker; bot commits.
- Keeping evidence beyond GitHub's default artifact retention (a git or Release
  archive comes later).
- Running the Rego policies against a real config input (there isn't one yet).
- The FRR tracker (`frr-tracker.yaml`). The same pattern could follow later.

## Approach
- New `compliance-20x/tools/evidence.py` with two subcommands:
  - `drift`: exits 1 and prints every problem when drift is found.
  - `report --result <id>=<outcome>... --out <json> --summary <md>`: writes the
    JSON report and the Markdown table.

  Paths and tracker/dataset loading live in a shared `tools/common.py` that
  `ksi.py`, `frr.py` and `evidence.py` all use. KSI tags come from the
  `#   ksi: KSI-XXX-YYY` lines of METADATA blocks attached to rules.
- Known check IDs, defined once as a constant in `evidence.py`, match the CI
  step ids. Each check is scoped narrowly, so an unrelated failure does not
  contradict a KSI:
  - `app-tests`: `pytest tests/test_app.py`;
  - `tooling-tests`: the rest of pytest (compliance tooling tests);
  - `dataset-validate`: the dataset schema check;
  - `tracker-drift`: `evidence.py drift`;
  - `opa-test-20x`: `opa test policy/fedramp_20x/`;
  - `opa-test-rev5`: `opa test policy/fedramp_rev5/`.
- `ksi-tracker.yaml` gains an optional `checks:` list, documented in the file's
  header comment. Seed it for the 10 non-`not_started` KSIs:
  - the 4 Rego-backed ones → `[opa-test-20x, tracker-drift]` (the policy
    passes its tests, and the tracker's claim about it is consistent);
  - KSI-MLA-LET → `[app-tests]` (the audit-log test);
  - KSI-CMT-VTD and KSI-CMT-LMC → all six;
  - Dependabot-only ones (SCR-MIT, SCR-MON, SVC-EIS) → none (`unchecked`, which
    is allowed because they are `in_progress`).
- `.github/workflows/ci.yml`:
  - give the check steps `id:`s and run each with `if: !cancelled()`, so one
    failure does not turn the others into `skipped`;
  - add a `tracker-drift` step;
  - add report and `actions/upload-artifact` steps with `if: always()` that take
    `steps.<id>.outcome`. The upload fails if the JSON is missing. Earlier
    failures still fail the job.
- Tests go in `tests/test_evidence.py` and use temp-dir fixtures (a small
  tracker plus Rego files), so they run under the harness check.
- Update `compliance-20x/README.md` and CLAUDE.md.
- The real-repo drift check runs as its own CI step (and in the harness
  check), not as a pytest test, so a drift problem shows up only as
  `tracker-drift`.
- Main risk: a check ID silently drifting from the CI step names. Mitigation:
  `report` rejects unknown `--result` IDs, and `drift` rejects unknown `checks:`
  IDs.

## Acceptance criteria
- [x] `uv run python compliance-20x/tools/evidence.py drift` exits 0 on the
      current repo.
- [x] In tests, `drift` exits 1 and names the KSI for each drift case above.
- [x] `report` with `--result opa-test-20x=failure` marks KSI-SVC-SIN as
      `contradicted`. With all checks `success`, it marks it `supported` (test).
- [x] `report` rejects an unknown `--result` ID with exit 1 (test).
- [ ] A CI run on the pushed branch shows the drift step, a `ksi-evidence`
      artifact, and a KSI table in the job summary. Check this in the Actions UI.
- [ ] Deliberately breaking a 20x opa test on a branch still uploads the artifact,
      and the summary shows `contradicted`. Check this in the Actions UI, then
      revert.
- [x] `ksi-tracker.yaml` is unchanged apart from the added `checks:` lists and
      the header comment (`git diff`).
- [x] `uv run pytest -q && opa test policy/` passes.
- [x] A cancelled step's outcome (`--result opa-test-20x=cancelled`) still
      produces the report, with that KSI `contradicted` (test).
- [x] A failing Rev5 opa test or tooling test does not contradict KSI-SVC-SIN
      or KSI-MLA-LET (test).

## Slices
- [x] 1. **Drift gate.** `evidence.py drift` covers the policy and tag cases
      (the first three bullets), with tests and a CI step. The current repo
      passes, and CI runs it.
- [x] 2. **Evidence report.** Add `checks:` to the tracker, extend drift with the
      unknown-ID and implemented-without-checks cases, add `evidence.py report`
      with tests, wire `if: always()` reporting, the artifact and the job summary
      into CI, and update the docs.

- [x] 3. **Review fixes.** Narrow check IDs, `cancelled` outcome, drift as a
      reported check, malformed-entry and status validation, METADATA-attached
      tags, recursive policy scan, `policy:` lists, shared `common.py`.

## Open questions
None.
