#!/usr/bin/env python3
"""Check ksi-tracker.yaml against the 20x Rego policies, and turn CI check
outcomes into per-KSI evidence.

Usage:
    evidence.py drift
        Exit 1 and list every problem when the tracker and the policies
        disagree, or a tracker entry is malformed. Exit 0 when they match.

    evidence.py report --result app-tests=success --result opa-test-20x=failure ...
                       [--out ksi-evidence.json] [--summary summary.md]
        Write a per-KSI evidence report (JSON) and a Markdown table. A mapped
        check with no --result counts as skipped. Inside GitHub Actions the run
        URL and commit SHA are filled in; elsewhere they are null. Without
        --summary the table is printed to stdout.

Options:
    --root DIR    Repo root to check (default: this repo). Used by tests.
"""
import argparse
import json
import os
import posixpath
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import common

POLICY_DIR = Path("policy") / "fedramp_20x"

# Check IDs a tracker `checks:` list may name. Each one is the `id:` of a step
# in .github/workflows/ci.yml whose outcome is passed to `report --result`.
KNOWN_CHECKS = (
    "app-tests",         # pytest tests/test_app.py
    "tooling-tests",     # the rest of pytest (compliance tooling)
    "dataset-validate",  # validate_dataset.py
    "tracker-drift",     # evidence.py drift
    "opa-test-20x",      # opa test policy/fedramp_20x/
    "opa-test-rev5",     # opa test policy/fedramp_rev5/
)
# GitHub's steps.<id>.outcome values. `cancelled` happens when a run is
# cancelled or times out; it still has to produce a report.
OUTCOMES = ("success", "failure", "skipped", "cancelled")
STATUSES = ("not_started", "in_progress", "implemented")
ACTIVE_STATUSES = ("in_progress", "implemented")

METADATA_START = re.compile(r"^\s*#\s*METADATA\s*$")
KSI_LINE = re.compile(r"^\s*#\s*ksi:\s*(KSI-[A-Z]+-[A-Z]+)\b")
NOT_A_RULE = re.compile(r"^\s*(package|import)\b")


def ksi_tags(path):
    """KSI IDs tagged in METADATA blocks that sit directly on a rule.

    A block is the run of comment lines after `# METADATA`. It only counts if
    the very next line is code (a rule), so a block left behind by a deleted
    or commented-out rule, or one followed by a blank line, is ignored.
    """
    lines = path.read_text().splitlines()
    tags = set()
    i = 0
    while i < len(lines):
        if not METADATA_START.match(lines[i]):
            i += 1
            continue
        j = i + 1
        while (
            j < len(lines)
            and lines[j].lstrip().startswith("#")
            and not METADATA_START.match(lines[j])
        ):
            j += 1
        attached = (
            j < len(lines)
            and lines[j].strip()
            and not lines[j].lstrip().startswith("#")
            and not NOT_A_RULE.match(lines[j])
        )
        if attached:
            for line in lines[i + 1 : j]:
                m = KSI_LINE.match(line)
                if m:
                    tags.add(m.group(1))
        i = j
    return tags


def policy_files(root):
    """Non-test .rego files anywhere under policy/fedramp_20x/, repo-relative."""
    return sorted(
        p.relative_to(root).as_posix()
        for p in (root / POLICY_DIR).rglob("*.rego")
        if not p.name.endswith("_test.rego")
    )


def norm(path):
    return posixpath.normpath(path)


def entry_policies(entry):
    """`policy:` as a list of normalized paths, or None if malformed."""
    policy = entry.get("policy")
    if policy is None:
        return []
    if isinstance(policy, str):
        return [norm(policy)]
    if isinstance(policy, list) and all(isinstance(p, str) for p in policy):
        return [norm(p) for p in policy]
    return None


def entry_checks(entry):
    """`checks:` as a list of strings, or None if malformed."""
    checks = entry.get("checks")
    if checks is None:
        return []
    if isinstance(checks, list) and all(isinstance(c, str) for c in checks):
        return checks
    return None


def find_drift(root):
    tracker = common.load_tracker(common.KSI_TRACKER, root)
    problems = []
    policies = {}  # ksi -> [normalized paths], for well-formed entries

    for ksi, entry in sorted(tracker.items()):
        if not isinstance(entry, dict):
            problems.append(f"{ksi}: entry is not a mapping (got {entry!r})")
            continue

        status = entry.get("status")
        if status not in STATUSES:
            problems.append(
                f"{ksi}: status {status!r} is not one of {', '.join(STATUSES)}"
            )

        paths = entry_policies(entry)
        if paths is None:
            problems.append(
                f"{ksi}: policy: must be a path or a list of paths "
                f"(got {entry.get('policy')!r})"
            )
            paths = []
        policies[ksi] = paths
        for policy in paths:
            path = root / policy
            if not path.is_file():
                problems.append(f"{ksi}: policy file {policy} does not exist")
            elif ksi not in ksi_tags(path):
                problems.append(
                    f"{ksi}: policy file {policy} has no METADATA `ksi: {ksi}` "
                    "tag on a rule"
                )

        checks = entry_checks(entry)
        if checks is None:
            problems.append(
                f"{ksi}: checks: must be a list of check IDs "
                f"(got {entry.get('checks')!r})"
            )
            continue
        for check in checks:
            if check not in KNOWN_CHECKS:
                problems.append(
                    f"{ksi}: unknown check ID {check!r} in checks: "
                    f"(known: {', '.join(KNOWN_CHECKS)})"
                )
        if status == "implemented" and not checks:
            problems.append(f"{ksi}: status is implemented but checks: is empty")

    for rel in policy_files(root):
        for ksi in sorted(ksi_tags(root / rel)):
            if ksi not in tracker:
                problems.append(f"{ksi}: tagged in {rel} but missing from the tracker")
            elif ksi in policies and rel not in policies[ksi]:
                problems.append(
                    f"{ksi}: tagged in {rel} but the tracker's policy: does not "
                    f"name it (has {policies[ksi] or None})"
                )

    return problems


def verdict(status, outcomes):
    if not outcomes:
        return "unchecked"
    if all(o == "success" for o in outcomes.values()):
        return "supported"
    if status == "not_started":
        return "failing"
    # in_progress / implemented (or a malformed status drift already flags).
    return "contradicted"


def build_report(root, results, env=os.environ):
    tracker = common.load_tracker(common.KSI_TRACKER, root)
    dataset = common.load_dataset(root)
    run_url = sha = None
    if env.get("GITHUB_ACTIONS") == "true":
        sha = env.get("GITHUB_SHA")
        run_url = (
            f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{env.get('GITHUB_REPOSITORY')}/actions/runs/{env.get('GITHUB_RUN_ID')}"
        )

    ksis = {}
    for ksi, entry in sorted(tracker.items()):
        # Malformed entries are reported by `drift`; here they just get no checks.
        entry = entry if isinstance(entry, dict) else {}
        status = entry.get("status")
        checks = entry_checks(entry) or []
        outcomes = {c: results.get(c, "skipped") for c in checks}
        ksis[ksi] = {
            "name": entry.get("name"),
            "status": status,
            "checks": outcomes,
            "verdict": verdict(status, outcomes),
        }

    return {
        "commit_sha": sha,
        "run_url": run_url,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_version": dataset.get("info", {}).get("version"),
        "check_results": {c: results.get(c, "skipped") for c in KNOWN_CHECKS},
        "ksis": ksis,
    }


def render_summary(report):
    lines = ["## KSI evidence", ""]
    drift = report["check_results"].get("tracker-drift")
    if drift != "success":
        lines += [
            f"> **Warning:** `tracker-drift` was `{drift}`. The tracker and the "
            "20x policies may disagree, so the KSI-to-check mapping below may "
            "be wrong.",
            "",
        ]
    lines += [
        f"Commit: `{report['commit_sha'] or 'null'}` · Dataset: `{report['dataset_version']}`"
        f" · Generated: {report['generated_at']}",
        f"Run: {report['run_url'] or 'null'}",
        "",
        "Checks: "
        + ", ".join(f"{c}: {o}" for c, o in report["check_results"].items()),
        "",
        "| KSI | Status | Checks | Verdict |",
        "|---|---|---|---|",
    ]
    for ksi, row in report["ksis"].items():
        if not row["checks"] and row["status"] == "not_started":
            continue
        checks = ", ".join(f"{c}: {o}" for c, o in row["checks"].items()) or "—"
        lines.append(f"| {ksi} | {row['status']} | {checks} | **{row['verdict']}** |")
    return "\n".join(lines) + "\n"


def parse_results(pairs):
    results, errors = {}, []
    for pair in pairs or []:
        check, sep, outcome = pair.partition("=")
        if not sep:
            errors.append(f"--result {pair!r}: expected <check>=<outcome>")
        elif check not in KNOWN_CHECKS:
            errors.append(
                f"--result {pair!r}: unknown check ID {check!r} "
                f"(known: {', '.join(KNOWN_CHECKS)})"
            )
        elif outcome not in OUTCOMES:
            errors.append(
                f"--result {pair!r}: unknown outcome {outcome!r} "
                f"(known: {', '.join(OUTCOMES)})"
            )
        else:
            results[check] = outcome
    return results, errors


def cmd_report(args):
    results, errors = parse_results(args.result)
    if errors:
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        return 1
    report = build_report(args.root, results)
    summary = render_summary(report)
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")
    if args.summary:
        with open(args.summary, "a") as f:
            f.write(summary)
    else:
        print(summary, end="")
    return 0


def cmd_drift(args):
    problems = find_drift(args.root)
    if problems:
        print(f"Tracker drift: {len(problems)} problem(s)")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("OK: ksi-tracker.yaml matches the 20x policies.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=common.REPO_ROOT)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("drift")
    rep = sub.add_parser("report")
    rep.add_argument("--result", action="append", metavar="CHECK=OUTCOME")
    rep.add_argument("--out", metavar="JSON")
    rep.add_argument("--summary", metavar="MD", help="append the table here")
    args = parser.parse_args(argv)
    return {"drift": cmd_drift, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
