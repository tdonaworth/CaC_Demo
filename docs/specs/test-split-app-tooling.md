# Explicit app vs tooling test split

Status: Approved

Depends on: `ksi-evidence-ci`. Code-review finding 4.

## Why
`tooling-tests` is "every pytest test except `tests/test_app.py`". A new app
test file is therefore counted as compliance-tooling evidence, and its failures
contradict KSI-CMT-VTD/LMC while `app-tests` (KSI-MLA-LET) still says success.
The check-to-KSI mapping can go wrong without anyone noticing.

## Behavior
- Tests live in `tests/app/` (Flask app; check `app-tests`) or `tests/tooling/`
  (compliance tooling; check `tooling-tests`). CI runs each folder separately.
- A guard test in `tests/tooling/` fails if any git-tracked or untracked but
  not ignored `test_*.py` (from `git ls-files --cached --others
  --exclude-standard`, so `.venv/` is skipped) sits outside `tests/app/` and
  `tests/tooling/`, and names the file. So a misplaced test turns `tooling-tests` red with a clear
  message.
- `uv run pytest` with no arguments still runs everything.

## Out of scope
- Changing which KSIs map to which check.

## Approach
- `git mv tests/test_app.py tests/app/` and `tests/test_evidence.py
  tests/tooling/`. Fix `REPO` / path calculations in the moved files.
- `pyproject.toml`: `[tool.pytest.ini_options] testpaths = ["tests"]`.
- `ci.yml`: `app-tests` runs `uv run pytest tests/app`, `tooling-tests` runs
  `uv run pytest tests/tooling`.
- Update CLAUDE.md's repo layout and the `ksi-evidence-ci` spec / README check
  ID descriptions.
- Risk: Flask app import paths in the moved test. Check they still resolve.

## Acceptance criteria
- [ ] `uv run pytest tests/app -q` runs only the app tests; `uv run pytest
      tests/tooling -q` runs only the tooling tests; together they equal
      `uv run pytest -q`.
- [ ] Test: guard passes on the repo; with a temp `tests/test_stray.py` it fails
      and names that file (run by hand, then delete it).
- [ ] CI run on the branch: both steps green, artifact uploaded (GitHub API).
- [ ] Harness check passes.

## Slices
- [ ] 1. Move files, `testpaths`, guard test, CI commands, docs.

## Open questions
None.
