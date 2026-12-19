"""Paths and loaders shared by the compliance-20x tools (ksi.py, frr.py,
evidence.py). Every loader takes the repo root, so tests can point the tools
at a temp-dir repo."""
import json
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# Repo-relative locations.
DATASET = Path("compliance-20x") / "data" / "fedramp-consolidated-rules.json"
KSI_TRACKER = Path("compliance-20x") / "ksi-tracker.yaml"
FRR_TRACKER = Path("compliance-20x") / "frr-tracker.yaml"


def load_dataset(root=REPO_ROOT):
    return json.loads((root / DATASET).read_text())


def load_tracker(path, root=REPO_ROOT):
    """Load a tracker YAML file (`path` is repo-relative). Empty file -> {}."""
    return yaml.safe_load((root / path).read_text()) or {}
