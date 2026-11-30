"""Paths and helpers shared by every training script."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "ai" / "data" / "raw"
DATA = ROOT / "api" / "data"      # files the API serves
MODELS = ROOT / "api" / "models"  # trained models the API loads
REPORTS = ROOT / "api" / "reports"  # test results, also shown in the app
SEED = 7


def save_report(name: str, report: dict) -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{name}.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report, indent=2))
