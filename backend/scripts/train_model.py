"""Train, compare (logistic regression / random forest / gradient boosting) and register the landslide model.
Refuses (and says why) when the dataset has too few positives - it never produces a fake model.
Usage: python scripts/train_model.py [--csv data/processed/ml_dataset.csv] [--register]"""
import argparse
import json
from pathlib import Path

import _common
import pandas as pd

from app.core.errors import InsufficientData
from app.ml.train import train_and_evaluate


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--csv", default=str(_common.PROCESSED / "ml_dataset.csv")); ap.add_argument("--register", action="store_true"); a = ap.parse_args()
    if not Path(a.csv).exists():
        raise SystemExit(f"{a.csv} not found. Run scripts/build_ml_dataset.py first (needs the NASA catalog + internet).")
    df = pd.read_csv(a.csv, parse_dates=["event_day"])
    out = _common.BACKEND.parent / "data" / "models"
    try:
        meta = train_and_evaluate(df, out, data_provenance={"dataset_csv": a.csv, "rows": int(len(df))})
    except InsufficientData as e:
        raise SystemExit(f"NOT TRAINED: {e.message}")
    print(json.dumps({k: meta[k] for k in ("model_id", "selected", "splits", "test_metrics", "spatial_group_cv")}, indent=2))
    if a.register:
        from app.repositories import repo
        from app.services import risk
        admin = repo("users").find_one({"role": "admin"})
        print("registered:", risk.register_model(admin, str(out / (meta["model_id"] + ".metrics.json")))["model_id"])


main()
