"""Tests for compliance-20x/tools/evidence.py, using small temp-dir repos."""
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


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo(tmp_path):
    """A minimal repo whose tracker and policies agree."""
    (tmp_path / "policy" / "fedramp_20x").mkdir(parents=True)
    (tmp_path / "policy" / "fedramp_20x" / "example.rego").write_text(POLICY)
    (tmp_path / "policy" / "fedramp_20x" / "example_test.rego").write_text(POLICY_TEST)
    (tmp_path / "compliance-20x").mkdir()
    write_tracker(
        tmp_path,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
KSI-IAM-APM:
  status: not_started
  policy: null
""",
    )
    return tmp_path


def write_tracker(root, text):
    (root / "compliance-20x" / "ksi-tracker.yaml").write_text(text)


def test_drift_passes_on_real_repo():
    result = run(REPO, "drift")
    assert result.returncode == 0, result.stdout + result.stderr


def test_drift_passes_on_consistent_fixture(repo):
    result = run(repo, "drift")
    assert result.returncode == 0, result.stdout


def test_drift_missing_policy_path(repo):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
KSI-IAM-APM:
  status: in_progress
  policy: policy/fedramp_20x/nope.rego
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-IAM-APM" in result.stdout
    assert "does not exist" in result.stdout


def test_drift_policy_does_not_tag_ksi(repo):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
KSI-IAM-APM:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-IAM-APM" in result.stdout
    assert "no METADATA" in result.stdout


def test_drift_tag_not_named_in_tracker(repo):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: null
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-SVC-SIN" in result.stdout
    assert "tagged in policy/fedramp_20x/example.rego" in result.stdout
    # The tag in example_test.rego is ignored.
    assert "KSI-IAM-APM" not in result.stdout


def test_drift_unknown_check_id(repo):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
  checks: [opa-test, lint]
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-SVC-SIN" in result.stdout
    assert "unknown check ID 'lint'" in result.stdout


def test_drift_implemented_without_checks(repo):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: in_progress
  policy: policy/fedramp_20x/example.rego
KSI-CMT-VTD:
  status: implemented
  policy: null
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-CMT-VTD" in result.stdout
    assert "implemented but checks: is empty" in result.stdout


# --- report ---------------------------------------------------------------

ALL_SUCCESS = ["--result", "pytest=success", "--result", "dataset-validate=success",
               "--result", "opa-test=success"]


def report(root, tmp_path, *results, env_extra=None):
    out = tmp_path / "out.json"
    summary = tmp_path / "summary.md"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITHUB_")}
    env.update(env_extra or {})
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "report", *results,
         "--out", str(out), "--summary", str(summary)],
        capture_output=True, text=True, env=env,
    )
    data = json.loads(out.read_text()) if out.exists() else None
    md = summary.read_text() if summary.exists() else None
    return result, data, md


def test_report_opa_failure_contradicts_svc_sin(tmp_path):
    result, data, md = report(
        REPO, tmp_path, "--result", "pytest=success",
        "--result", "dataset-validate=success", "--result", "opa-test=failure",
    )
    assert result.returncode == 0, result.stderr
    sin = data["ksis"]["KSI-SVC-SIN"]
    assert sin["checks"] == {"opa-test": "failure"}
    assert sin["verdict"] == "contradicted"
    assert "| KSI-SVC-SIN | in_progress | opa-test: failure | **contradicted** |" in md


def test_report_all_success_supports_svc_sin(tmp_path):
    result, data, md = report(REPO, tmp_path, *ALL_SUCCESS)
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "supported"
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "supported"
    # Dependabot-only KSIs have no checks mapped.
    assert data["ksis"]["KSI-SCR-MON"]["verdict"] == "unchecked"


def test_report_rejects_unknown_result_id(tmp_path):
    result, data, _ = report(REPO, tmp_path, "--result", "lint=success")
    assert result.returncode == 1
    assert "unknown check ID 'lint'" in result.stderr
    assert data is None


def test_report_missing_result_counts_as_skipped(tmp_path):
    result, data, _ = report(REPO, tmp_path, "--result", "pytest=success")
    assert data["ksis"]["KSI-CMT-VTD"]["checks"]["opa-test"] == "skipped"
    assert data["ksis"]["KSI-CMT-VTD"]["verdict"] == "contradicted"


def test_report_not_started_with_failure_is_failing(repo, tmp_path):
    write_tracker(
        repo,
        """
KSI-SVC-SIN:
  status: not_started
  policy: policy/fedramp_20x/example.rego
  checks: [opa-test]
KSI-IAM-APM:
  status: not_started
  policy: null
""",
    )
    data_dir = repo / "compliance-20x" / "data"
    data_dir.mkdir()
    (data_dir / "fedramp-consolidated-rules.json").write_text('{"info": {"version": "test-1"}}')
    result, data, md = report(repo, tmp_path, "--result", "opa-test=failure")
    assert result.returncode == 0, result.stderr
    assert data["ksis"]["KSI-SVC-SIN"]["verdict"] == "failing"
    assert data["dataset_version"] == "test-1"
    # not_started with no checks is left out of the table.
    assert "KSI-IAM-APM" not in md
    assert "KSI-SVC-SIN" in md


def test_report_run_fields_null_outside_actions(tmp_path):
    _, data, _ = report(REPO, tmp_path, *ALL_SUCCESS)
    assert data["run_url"] is None
    assert data["commit_sha"] is None
    assert data["generated_at"].endswith("Z")


def test_report_run_fields_inside_actions(tmp_path):
    _, data, _ = report(REPO, tmp_path, *ALL_SUCCESS, env_extra={
        "GITHUB_ACTIONS": "true", "GITHUB_SHA": "abc123",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "42",
    })
    assert data["commit_sha"] == "abc123"
    assert data["run_url"] == "https://github.com/o/r/actions/runs/42"


def test_drift_tagged_ksi_missing_from_tracker(repo):
    write_tracker(
        repo,
        """
KSI-IAM-APM:
  status: not_started
  policy: null
""",
    )
    result = run(repo, "drift")
    assert result.returncode == 1
    assert "KSI-SVC-SIN: tagged in policy/fedramp_20x/example.rego but missing from the tracker" in result.stdout
