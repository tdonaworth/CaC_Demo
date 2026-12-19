# KSI evidence in CI

Status: Approved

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
  - a non-test `policy/fedramp_20x/*.rego` file tags a KSI whose tracker entry
    does not name that file in `policy:`;
  - a `checks:` entry is not a known check ID;
  - a KSI with status `implemented` has no `checks:`.
- **Evidence report.** Every run (pass or fail) uploads a `ksi-evidence`
  workflow artifact that holds `ksi-evidence.json`. The run's job summary shows a
  Markdown table with one row per KSI that has `checks:` or a status other than
  `not_started`. Report fields:
  - run-level: commit SHA, run URL, UTC timestamp, dataset version;
  - per KSI: tracker status, each mapped check with its outcome
    (`success` / `failure` / `skipped`), and a verdict:
    - `supported`: all mapped checks succeeded;
    - `contradicted`: the status is `in_progress` or `implemented` and a mapped
      check failed or was skipped;
    - `unchecked`: no checks are mapped;
    - `failing`: the status is `not_started` and a mapped check failed or was
      skipped.
- **Report only.** CI never edits `ksi-tracker.yaml`. Status stays a human
  decision.
- **Local runs.** Both commands run locally. Pass check outcomes as arguments,
  for example
  `uv run python compliance-20x/tools/evidence.py report --result pytest=success ...`.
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

  Reuse the `ROOT` / `TRACKER` / dataset loading pattern from `ksi.py`. KSI tags
  come from a regex over the `#   ksi: KSI-XXX-YYY` metadata lines.
- Known check IDs, defined once as a constant in `evidence.py`, match the CI
  steps: `pytest`, `dataset-validate`, `opa-test`.
- `ksi-tracker.yaml` gains an optional `checks:` list, documented in the file's
  header comment. Seed it for the 10 non-`not_started` KSIs:
  - the 4 Rego-backed ones → `[opa-test]`;
  - KSI-MLA-LET → `[pytest]` (the audit-log test);
  - KSI-CMT-VTD and KSI-CMT-LMC → all three;
  - Dependabot-only ones (SCR-MIT, SCR-MON, SVC-EIS) → none (`unchecked`, which
    is allowed because they are `in_progress`).
- `.github/workflows/ci.yml`:
  - give the check steps `id:`s;
  - add a `drift` step;
  - add report and `actions/upload-artifact` steps with `if: always()` that take
    `steps.<id>.outcome`. Earlier failures still fail the job.
- Tests go in `tests/test_evidence.py` and use temp-dir fixtures (a small
  tracker plus Rego files), so they run under the harness check.
- Update `compliance-20x/README.md` and CLAUDE.md.
- Main risk: a check ID silently drifting from the CI step names. Mitigation:
  `report` rejects unknown `--result` IDs, and `drift` rejects unknown `checks:`
  IDs.

## Acceptance criteria
- [ ] `uv run python compliance-20x/tools/evidence.py drift` exits 0 on the
      current repo.
- [ ] In tests, `drift` exits 1 and names the KSI for each of the five drift
      cases above.
- [ ] `report` with `--result opa-test=failure` marks KSI-SVC-SIN as
      `contradicted`. With all checks `success`, it marks it `supported` (test).
- [ ] `report` rejects an unknown `--result` ID with exit 1 (test).
- [ ] A CI run on the pushed branch shows the drift step, a `ksi-evidence`
      artifact, and a KSI table in the job summary. Check this in the Actions UI.
- [ ] Deliberately breaking an opa test on a branch still uploads the artifact,
      and the summary shows `contradicted`. Check this in the Actions UI, then
      revert.
- [ ] `ksi-tracker.yaml` is unchanged apart from the added `checks:` lists and
      the header comment (`git diff`).
- [ ] `uv run pytest -q && opa test policy/` passes.

## Slices
- [ ] 1. **Drift gate.** `evidence.py drift` covers the policy and tag cases
      (the first three bullets), with tests and a CI step. The current repo
      passes, and CI runs it.
- [ ] 2. **Evidence report.** Add `checks:` to the tracker, extend drift with the
      unknown-ID and implemented-without-checks cases, add `evidence.py report`
      with tests, wire `if: always()` reporting, the artifact and the job summary
      into CI, and update the docs.

## Open questions
None.
