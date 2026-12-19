# Drift checks KSI IDs against the dataset and tagged-but-not-started

Status: Approved

Depends on: `ksi-evidence-ci`; build after `evidence-broken-input` so drift
reuses its safe dataset loading. Code-review finding 5.

## Why
Drift only compares the tracker with policy tags. If both carry the same typo
(`KSI-SVC-SNI`), it passes even though that KSI doesn't exist. And a KSI
enforced by a live, tagged rule can stay `not_started`, so the tracker
understates coverage.

## Behavior
Drift also fails (exit 1, one line per problem, naming the KSI) when:
- a tracker KSI ID is not an indicator in the vendored dataset;
- a KSI tagged in a non-test 20x policy is not in the dataset (named with the
  file);
- a KSI tagged in a non-test 20x policy has tracker status `not_started`
  ("tagged in <file> but status is not_started; move it to in_progress or
  remove the tag").

CI still never edits the tracker; a person changes the status. The current repo
passes.

## Out of scope
- Dataset IDs missing from the tracker (`ksi.py tracker-status` already shows
  these, and they aren't contradictions).

## Approach
- `evidence.py find_drift`: load the dataset's KSI indicator IDs (same walk as
  `ksi.py cmd_tracker_status`; move that into `common.py` as
  `ksi_indicator_ids(dataset)` and use it from both).
- Test fixtures get a tiny dataset with `KSI` themes and indicators.
- Update the drift list in README and the `ksi-evidence-ci` spec.
- Risk: dataset refreshes that rename indicators will now fail CI. That's the
  point, but the README's dataset-refresh section should say so.

## Acceptance criteria
- [ ] Test: tracker entry `KSI-SVC-SNI` not in fixture dataset → drift names it.
- [ ] Test: a tag of an ID not in the dataset → drift names the ID and file.
- [ ] Test: tagged KSI with `status: not_started` → drift names it.
- [ ] `evidence.py drift` exits 0 on the real repo.
- [ ] `ksi.py tracker-status` output is unchanged on the real repo (diff before
      and after).
- [ ] Harness check passes.

## Slices
- [ ] 1. `ksi_indicator_ids` in `common.py`, the three new drift rules, tests,
      docs.

## Open questions
None.
