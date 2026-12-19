# `incomplete` verdict for checks that didn't run

Status: Approved

Depends on: `ksi-evidence-ci`. Code-review finding 2.

## Why
A KSI is reported `contradicted` (or `failing`) when a mapped check was only
`skipped` or `cancelled`. A cancelled run or a failed `uv sync` then saves a
false negative compliance finding in the evidence artifact. A check that never
ran is not evidence against the KSI.

## Behavior
Verdicts, checked in this order:
- `unchecked`: no checks are mapped.
- `contradicted`: status `in_progress` or `implemented`, and a mapped check is
  `failure`.
- `failing`: status `not_started`, and a mapped check is `failure`.
- `incomplete`: no mapped check is `failure`, but at least one is `skipped` or
  `cancelled`.
- `supported`: every mapped check is `success`.

So a real failure always wins over a check that didn't run. The summary table
and JSON use the new value. Nothing else about the report changes.

## Out of scope
- Treating `incomplete` specially in CI (it doesn't change the job result).

## Approach
- Change `verdict()` in `compliance-20x/tools/evidence.py`. Update the tests
  that currently expect `contradicted` for skipped or cancelled checks.
- Update the verdict list in `docs/specs/ksi-evidence-ci.md` and
  `compliance-20x/README.md`.
- Risk: someone reading old artifacts sees `contradicted` where new ones would
  say `incomplete`. Acceptable, since artifacts expire.

## Acceptance criteria
- [ ] Test: `--result opa-test-20x=cancelled`, everything else success →
      KSI-SVC-SIN `incomplete`.
- [ ] Test: only `--result app-tests=success` (others missing, so skipped) →
      KSI-CMT-VTD `incomplete`, KSI-MLA-LET `supported`.
- [ ] Test: one mapped check `failure` and another `skipped` → `contradicted`
      for in_progress, `failing` for not_started.
- [ ] README and the `ksi-evidence-ci` spec list the five verdicts as above.
- [ ] Harness check passes.

## Slices
- [ ] 1. New `verdict()` logic, tests, doc updates.

## Open questions
None.
