"""Tests for compliance-20x/tools/evidence.py, using small temp-dir repos.

The real repo's drift check is not a test here: it runs as its own CI step
(`tracker-drift`), so a drift problem doesn't also fail `tooling-tests`.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "compliance-20x" / "tools" / "evidence.py"

POLICY = """package fedramp_20x.example

# METADATA
# title: Example
# custom:
#   ksi: KSI-SVC-SIN (Securing Information)
deny contains msg if {
	input.tls_enabled == false
	msg := "tls"
}
"""

POLICY_TEST = """package fedramp_20x.example_test

# METADATA
# custom:
#   ksi: KSI-IAM-APM (only in a test file, must be ignored)
test_x if { true }
"""

CONSISTENT_TRACKER = """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
KSI-IAM-APM:
  status: not_started
  policy: null
"""


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True,
        text=True,
    )


def write_tracker(root, text):
    (root / "compliance-20x" / "ksi-tracker.yaml").write_text(text)


def write_policy(root, rel, text):
    path = root / "policy" / "fedramp_20x" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def repo(tmp_path):
    """A minimal repo whose tracker and policies agree."""
    write_policy(tmp_path, "example.rego", POLICY)
    write_policy(tmp_path, "example_test.rego", POLICY_TEST)
    (tmp_path / "compliance-20x" / "data").mkdir(parents=True)
    (tmp_path / "compliance-20x" / "data" / "fedramp-consolidated-rules.json").write_text(
        '{"info": {"version": "test-1"}}'
    )
    write_tracker(tmp_path, CONSISTENT_TRACKER)
    return tmp_path


def assert_drift(repo, *expected):
    result = run(repo, "drift")
    assert result.returncode == 1, result.stdout
    for text in expected:
        assert text in result.stdout, result.stdout
    return result


# --- drift: passing --------------------------------------------------------

def test_drift_passes_on_consistent_fixture(repo):
    result = run(repo, "drift")
    assert result.returncode == 0, result.stdout


def test_drift_accepts_policy_list_and_unnormalized_path(repo):
    write_policy(repo, "net/tls.rego", POLICY)
    write_tracker(repo, """
KSI-SVC-SIN:
  status: in_progress
  policy:
  - ./policy/fedramp_20x/example.rego
  - policy/fedramp_20x/net/../net/tls.rego
""")
    result = run(repo, "drift")
    assert result.returncode == 0, result.stdout


# --- drift: the spec's cases -----------------------------------------------

def test_drift_missing_policy_path(repo):
    write_tracker(repo, CONSISTENT_TRACKER.replace(
        "status: not_started\n  policy: null",
        "status: in_progress\n  policy: policy/fedramp_20x/nope.rego"))
    assert_drift(repo, "KSI-IAM-APM", "does not exist")


def test_drift_policy_does_not_tag_ksi(repo):
    write_tracker(repo, CONSISTENT_TRACKER.replace(
        "status: not_started\n  policy: null",
        "status: in_progress\n  policy: policy/fedramp_20x/example.rego"))
    assert_drift(repo, "KSI-IAM-APM", "no METADATA")


def test_drift_tag_not_named_in_tracker(repo):
    write_tracker(repo, "KSI-SVC-SIN:\n  status: in_progress\n  policy: null\n")
    result = assert_drift(repo, "KSI-SVC-SIN", "tagged in policy/fedramp_20x/example.rego")
    # The tag in example_test.rego is ignored.
    assert "KSI-IAM-APM" not in result.stdout


def test_drift_tagged_ksi_missing_from_tracker(repo):
    write_tracker(repo, "KSI-IAM-APM:\n  status: not_started\n  policy: null\n")
    assert_drift(
        repo,
        "KSI-SVC-SIN: tagged in policy/fedramp_20x/example.rego but missing from the tracker",
    )


def test_drift_scans_subdirectories(repo):
    write_policy(repo, "iam/mfa.rego", POLICY.replace("KSI-SVC-SIN", "KSI-IAM-APM"))
    assert_drift(repo, "KSI-IAM-APM: tagged in policy/fedramp_20x/iam/mfa.rego")


def test_drift_unknown_check_id(repo):
    write_tracker(repo, CONSISTENT_TRACKER.replace(
        "policy: policy/fedramp_20x/example.rego",
        "policy: policy/fedramp_20x/example.rego\n  checks: [opa-test-20x, lint]"))
    assert_drift(repo, "KSI-SVC-SIN", "unknown check ID 'lint'")


def test_drift_implemented_without_checks(repo):
    write_tracker(repo, CONSISTENT_TRACKER + "KSI-CMT-VTD:\n  status: implemented\n  policy: null\n")
    assert_drift(repo, "KSI-CMT-VTD", "implemented but checks: is empty")


# --- drift: malformed entries ----------------------------------------------

@pytest.mark.parametrize("status", ["Implemented", "implemnted", "null"])
def test_drift_rejects_bad_status(repo, status):
    write_tracker(repo, CONSISTENT_TRACKER + f"KSI-CMT-VTD:\n  status: {status}\n  policy: null\n")
    assert_drift(repo, "KSI-CMT-VTD: status", "is not one of")


def test_drift_rejects_scalar_checks(repo):
    write_tracker(repo, CONSISTENT_TRACKER.replace(
        "policy: policy/fedramp_20x/example.rego",
        "policy: policy/fedramp_20x/example.rego\n  checks: opa-test-20x"))
    result = assert_drift(repo, "KSI-SVC-SIN: checks: must be a list")
    assert "unknown check ID 'o'" not in result.stdout


def test_drift_rejects_non_mapping_entry(repo):
    write_tracker(repo, CONSISTENT_TRACKER + "KSI-CMT-VTD: todo\n")
    result = assert_drift(repo, "KSI-CMT-VTD: entry is not a mapping")
    assert "Traceback" not in result.stderr


def test_drift_rejects_bad_policy_type(repo):
    write_tracker(repo, CONSISTENT_TRACKER.replace(
        "policy: policy/fedramp_20x/example.rego", "policy: {path: x}"))
    assert_drift(repo, "KSI-SVC-SIN: policy: must be a path or a list")


# --- drift: METADATA must be attached to a rule ------------------------------

def test_drift_ignores_tag_left_by_commented_out_rule(repo):
    write_policy(repo, "example.rego", """package fedramp_20x.example

# METADATA
# title: Example
# custom:
#   ksi: KSI-SVC-SIN (Securing Information)
# deny contains msg if {
# 	input.tls_enabled == false
# 	msg := "tls"
# }

allow if { true }
""")
    assert_drift(repo, "KSI-SVC-SIN: policy file policy/fedramp_20x/example.rego has no METADATA")


def test_drift_ignores_tag_left_by_deleted_rule(repo):
    write_policy(repo, "example.rego", """package fedramp_20x.example

# METADATA
# custom:
#   ksi: KSI-SVC-SIN (Securing Information)

# METADATA
# custom:
#   ksi: KSI-IAM-ELP
allow if { true }
""")
    write_tracker(repo, CONSISTENT_TRACKER + "KSI-IAM-ELP:\n  status: in_progress\n  policy: policy/fedramp_20x/example.rego\n")
    result = assert_drift(repo, "KSI-SVC-SIN: policy file")
    assert "KSI-IAM-ELP" not in result.stdout


# --- report ---------------------------------------------------------------

CHECKS = ("app-tests", "tooling-tests", "dataset-validate", "tracker-drift",
          "opa-test-20x", "opa-test-rev5")


def results(**overrides):
    args = []
    for check in CHECKS:
        outcome = overrides.get(check.replace("-", "_"), "success")
        args += ["--result", f"{check}={outcome}"]
    return args


def report(root, tmp_path, *args, env_extra=None):
    out = tmp_path / "out.json"
    summary = tmp_path / "summary.md"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update(env_extra or {})
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "report", *args,
         "--out", str(out), "--summary", str(summary)],
        capture_output=True, text=True, env=env,
    )
    data = json.loads(out.read_text()) if out.exists() else None
    md = summary.read_text() if summary.exists() else None
    return result, data, md


def test_report_opa_failure_contradicts_svc_sin(tmp_path):
    result, data, md = report(REPO, tmp_path, *results(opa_test_20x="failure"))
    assert result.returncode == 0, result.stderr
    sin = data["ksis"]["KSI-SVC-SIN"]
    assert sin["checks"] == {"opa-test-20x": "failure", "tracker-drift": "success"}
    assert sin["verdict"] == "contradicted"
    assert ("| KSI-SVC-SIN | in_progress | opa-test-20x: failure, tracker-drift: success"
            " | **contradicted** |") in md


def test_report_all_success_supports_svc_sin(tmp_path):
    result, data, md = report(REPO, tmp_path, *results())
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "supported"
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "supported"
    # Dependabot-only KSIs have no checks mapped.
    assert data["ksis"]["KSI-SCR-MON"]["verdict"] == "unchecked"
    assert "Warning" not in md


def test_report_unrelated_failures_do_not_contradict(tmp_path):
    _, data, _ = report(REPO, tmp_path, *results(opa_test_rev5="failure",
                                                 tooling_tests="failure"))
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "supported"
    assert data["ksis"]["KSI-MLA-LET"]["verdict"] == "supported"
    # CI-wide KSIs do depend on every check.
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "contradicted"


def test_report_drift_failure_contradicts_policy_ksis_and_warns(tmp_path):
    _, data, md = report(REPO, tmp_path, *results(tracker_drift="failure"))
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "contradicted"
    assert data["check_results"]["tracker-drift"] == "failure"
    assert "**Warning:** `tracker-drift` was `failure`" in md


def test_report_accepts_cancelled(tmp_path):
    result, data, md = report(REPO, tmp_path, *results(opa_test_20x="cancelled"))
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-SVC-SIN"]["checks"]["opa-test-20x"] == "cancelled"
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "contradicted"


def test_report_rejects_unknown_result_id(tmp_path):
    result, data, _ = report(REPO, tmp_path, "--result", "lint=success")
    assert result.returncode == 1
    assert "unknown check ID 'lint'" in result.stderr
    assert data is None


def test_report_rejects_unknown_outcome(tmp_path):
    result, data, _ = report(REPO, tmp_path, "--result", "app-tests=neutral")
    assert result.returncode == 1
    assert "unknown outcome 'neutral'" in result.stderr


def test_report_missing_result_counts_as_skipped(tmp_path):
    _, data, _ = report(REPO, tmp_path, "--result", "app-tests=success")
    assert data["ksis"]["KSI-CMT-VTD"]["checks"]["opa-test-20x"] == "skipped"
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "contradicted"
    assert data["check_results"]["opa-test-20x"] == "skipped"


def test_report_not_started_with_failure_is_failing(repo, tmp_path):
    write_tracker(repo, """
KSI-SVC-SIN:
  status: not_started
  policy: policy/fedramp_20x/example.rego
  checks: [opa-test-20x]
KSI-IAM-APM:
  status: not_started
  policy: null
""")
    result, data, md = report(repo, tmp_path, "--result", "opa-test-20x=failure")
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "failing"
    assert data["dataset_version"] == "test-1"
    # not_started with no checks is left out of the table.
    assert "KSI-IAM-APM" not in md
    assert "| KSI-SVC-SIN |" in md


def test_report_tolerates_malformed_entries(repo, tmp_path):
    write_tracker(repo, CONSISTENT_TRACKER + "KSI-CMT-VTD: todo\nKSI-CMT-LMC:\n  status: in_progress\n  checks: app-tests\n")
    result, data, _ = report(repo, tmp_path, *results())
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "unchecked"
    assert data["ksis"]["KSI-CMT-LMC"]["checks"] == {}


def test_report_run_fields_null_outside_actions(tmp_path):
    _, data, _ = report(REPO, tmp_path, *results())
    assert data["run_url"] is None
    assert data["commit_sha"] is None
    assert data["generated_at"].endswith("Z")


def test_report_run_fields_inside_actions(tmp_path):
    _, data, _ = report(REPO, tmp_path, *results(), env_extra={
        "GITHUB_ACTIONS": "true", "GITHUB_SHA": "abc123",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "42",
    })
    assert data["commit_sha"] == "abc123"
    assert data["run_url"] == "https://github.com/o/r/actions/runs/42"
