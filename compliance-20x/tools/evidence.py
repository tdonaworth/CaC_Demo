#!/usr/bin/env python3
"""Check ksi-tracker.yaml against the 20x Rego policies, and turn CI check
outcomes into per-KSI evidence.

Usage:
    evidence.py drift
        Exit 1 and list every problem when the tracker and the policies
        disagree. Exit 0 when they match.

    evidence.py report --result pytest=success --result opa-test=failure ...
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
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
TRACKER = Path("compliance-20x") / "ksi-tracker.yaml"
DATASET = Path("compliance-20x") / "data" / "fedramp-consolidated-rules.json"
POLICY_DIR = Path("policy") / "fedramp_20x"

# Check IDs a tracker `checks:` list may name. Each one is a step in
# .github/workflows/ci.yml whose outcome is passed to `report --result`.
KNOWN_CHECKS = ("pytest", "dataset-validate", "opa-test")
OUTCOMES = ("success", "failure", "skipped")
ACTIVE_STATUSES = ("in_progress", "implemented")

# `#   ksi: KSI-SVC-SIN (Securing Information)` inside a METADATA block.
KSI_TAG = re.compile(r"^\s*#\s*ksi:\s*(KSI-[A-Z]+-[A-Z]+)\b", re.MULTILINE)


def load_tracker(root):
    return yaml.safe_load((root / TRACKER).read_text()) or {}


def ksi_tags(path):
    return set(KSI_TAG.findall(path.read_text()))


def policy_files(root):
    """Non-test .rego files under policy/fedramp_20x/, as repo-relative paths."""
    return sorted(
        p.relative_to(root).as_posix()
        for p in (root / POLICY_DIR).glob("*.rego")
        if not p.name.endswith("_test.rego")
    )


def find_drift(root):
    tracker = load_tracker(root)
    problems = []

    for ksi, entry in sorted(tracker.items()):
        policy = (entry or {}).get("policy")
        if not policy:
            continue
        path = root / policy
        if not path.is_file():
            problems.append(f"{ksi}: policy file {policy} does not exist")
        elif ksi not in ksi_tags(path):
            problems.append(
                f"{ksi}: policy file {policy} has no METADATA `ksi: {ksi}` tag"
            )

    for rel in policy_files(root):
        for ksi in sorted(ksi_tags(root / rel)):
            entry = tracker.get(ksi) or {}
            if ksi not in tracker:
                problems.append(f"{ksi}: tagged in {rel} but missing from the tracker")
            elif entry.get("policy") != rel:
                problems.append(
                    f"{ksi}: tagged in {rel} but the tracker's policy: is "
                    f"{entry.get('policy')!r}"
                )

    for ksi, entry in sorted(tracker.items()):
        entry = entry or {}
        checks = entry.get("checks") or []
        for check in checks:
            if check not in KNOWN_CHECKS:
                problems.append(
                    f"{ksi}: unknown check ID {check!r} in checks: "
                    f"(known: {', '.join(KNOWN_CHECKS)})"
                )
        if entry.get("status") == "implemented" and not checks:
            problems.append(f"{ksi}: status is implemented but checks: is empty")

    return problems


def verdict(status, outcomes):
    if not outcomes:
        return "unchecked"
    if all(o == "success" for o in outcomes.values()):
        return "supported"
    if status in ACTIVE_STATUSES:
        return "contradicted"
    if status == "not_started":
        return "failing"
    # Unknown status with a failed check: still not supported.
    return "contradicted"


def build_report(root, results, env=os.environ):
    tracker = load_tracker(root)
    dataset = json.loads((root / DATASET).read_text())
    in_actions = env.get("GITHUB_ACTIONS") == "true"
    run_url = sha = None
    if in_actions:
        sha = env.get("GITHUB_SHA")
        run_url = (
            f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/"
            f"{env.get('GITHUB_REPOSITORY')}/actions/runs/{env.get('GITHUB_RUN_ID')}"
        )

    ksis = {}
    for ksi, entry in sorted(tracker.items()):
        entry = entry or {}
        status = entry.get("status")
        outcomes = {c: results.get(c, "skipped") for c in entry.get("checks") or []}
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
        "check_results": dict(results),
        "ksis": ksis,
    }


def render_summary(report):
    lines = [
        "## KSI evidence",
        "",
        f"Commit: `{report['commit_sha'] or 'null'}` · Dataset: `{report['dataset_version']}`"
        f" · Generated: {report['generated_at']}",
        f"Run: {report['run_url'] or 'null'}",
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
    parser.add_argument("--root", type=Path, default=ROOT)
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
