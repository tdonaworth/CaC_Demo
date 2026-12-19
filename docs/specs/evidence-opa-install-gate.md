# OPA install failure isn't reported as a policy failure

Status: Approved

Depends on: `evidence-incomplete-verdict` (needs `skipped` → `incomplete`).
Code-review finding 3.

## Why
If the OPA download fails, `opa-test-20x` and `opa-test-rev5` still run, fail
with "opa: not found", and four Rego-backed KSIs are recorded as
`contradicted`. The policies are fine; the tooling wasn't there. That is a
false compliance finding.

## Behavior
- The policy test steps run only if the OPA install step succeeded. Otherwise
  they are `skipped`, so the Rego-backed KSIs show `incomplete`.
- The report records infra step outcomes separately from checks: a run-level
  `infra` object (`{"opa-install": "<outcome>"}`) in the JSON, and an
  `Infra:` line in the summary. Infra outcomes never map to KSIs.
- If the install fails, the job still fails (the install step is red).
- Locally, `report --infra opa-install=<outcome>` sets it; when omitted, it is
  left out of the JSON and the summary.

## Out of scope
- Retrying or caching the OPA download.
- Recording other setup steps (checkout, uv) as infra. Could follow later.

## Approach
- `.github/workflows/ci.yml`: give "Install OPA" `id: opa-install`. Both opa
  test steps get `if: ${{ !cancelled() && steps.opa-install.outcome == 'success' }}`.
  The report step passes `--infra opa-install=${{ steps.opa-install.outcome }}`.
- `evidence.py`: `KNOWN_INFRA = ("opa-install",)`; `--infra` is validated like
  `--result` (unknown ID or outcome → exit 1).
- Update README and the `ksi-evidence-ci` spec.
- Risk: the `if:` expression has to be right. Check it with a real failing run.

## Acceptance criteria
- [ ] Test: `--infra opa-install=failure` plus `opa-test-20x=skipped` →
      KSI-SVC-SIN `incomplete`, JSON `infra == {"opa-install": "failure"}`,
      summary has an `Infra:` line.
- [ ] Test: `--infra bogus=success` exits 1.
- [ ] Real CI run on a branch with the OPA URL deliberately broken: install step
      red, both opa test steps skipped, artifact uploaded. Check via the
      GitHub API, then revert. (The summary text needs the Actions UI.)
- [ ] Normal CI run is green and the JSON has `infra.opa-install == "success"`.
- [ ] Harness check passes.

## Slices
- [ ] 1. `--infra` in `evidence.py`, workflow gating, tests, docs, and the
      real broken-download run.

## Open questions
None.
