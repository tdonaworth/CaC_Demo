# Parse Rego METADATA as YAML, once per file

Status: Approved

Depends on: `ksi-evidence-ci`. Code-review findings 6 and 7 (7 folded in).

## Why
`ksi_tags` matches one `ksi:` scalar per line, so a rule enforcing two KSIs
(`ksi: [KSI-IAM-APM, KSI-IAM-ELP]`, or a block list) looks untagged, and drift
reports false problems or misses real ones. It also re-reads the same file once
per tracker entry that points at it.

## Behavior
- A rule's KSI tags come from its METADATA block parsed as YAML (the format OPA
  itself uses): `custom.ksi` may be a string or a list of strings. A KSI ID is
  the leading `KSI-XXX-YYY` of each string, so `KSI-SVC-SIN (Securing
  Information)` still works.
- The "block must sit directly on a rule" rule stays as it is.
- A METADATA block that isn't valid YAML, or a `custom.ksi` that isn't a string
  or list of strings, or a string with no KSI ID, is a drift problem naming the
  file and line. (OPA would also reject invalid YAML at `opa test`.)
- Each policy file is parsed at most once per drift run.

## Out of scope
- Calling `opa inspect` instead of parsing in Python (adds an OPA dependency to
  drift and its tests).

## Approach
- `evidence.py`: keep the block-finding loop; strip the `# ` prefix from block
  lines and `yaml.safe_load` the result. Replace the per-line regex.
- Cache: build `{path: tags}` once in `find_drift` (or `functools.lru_cache`
  keyed on the resolved path), and use it in both loops.
- Update README's tag description.
- Risk: comment lines with odd indentation. Strip exactly one leading `#` and
  at most one following space, then let YAML handle indentation.

## Acceptance criteria
- [ ] Test: `ksi: [KSI-IAM-APM, KSI-IAM-ELP]` → both tags found.
- [ ] Test: block-list form (`ksi:` then `- KSI-...` lines) → both found.
- [ ] Test: `ksi: KSI-SVC-SIN (Securing Information)` still found.
- [ ] Test: invalid YAML in a METADATA block → drift names file and line.
- [ ] Test: `ksi: 42` → drift problem naming the file.
- [ ] Test: drift with 3 tracker entries pointing at one file reads it once
      (patch `Path.read_text` and count calls for that file, or check the
      cache).
- [ ] Existing METADATA-attachment tests still pass; `drift` exits 0 on the
      real repo; harness check passes.

## Slices
- [ ] 1. YAML parsing of METADATA blocks, per-file cache, tests, docs.

## Open questions
None.
