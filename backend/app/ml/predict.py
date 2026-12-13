"""Prediction from a persisted model. Refuses (never fabricates) when no valid model or inputs are missing."""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np

from app.core.errors import InsufficientData
from app.ml.features import FEATURES, validate_row

_cache: dict = {}


def load_bundle(path: str | Path) -> dict:
    p = str(path)
    if p not in _cache:
        _cache[p] = joblib.load(p)
    return _cache[p]


def predict_row(bundle: dict, row: dict) -> dict:
    problems = validate_row(row)
    if problems:
        raise InsufficientData("Cannot predict - invalid/missing inputs: " + ", ".join(problems) + ". Missing values are not replaced by zero.")
    x = np.array([[float(row[f]) for f in bundle["features"]]])
    model = bundle["model"]
    p = float(model.predict_proba(x)[0, 1])
    meta = bundle["meta"]
    out = {"kind": "ml_prediction", "probability": round(p, 4), "flag": bool(p >= bundle["threshold"]),
           "threshold": bundle["threshold"], "model_id": meta["model_id"], "algorithm": meta["algorithm"],
           "horizon": "target day / next 24 h window", "caveats": meta["caveats"],
           "interpretation": "Relative likelihood of a REPORTED rainfall-triggered landslide nearby; not a verified incident and not a calibrated real-world probability."}
    est = model[-1] if hasattr(model, "steps") else model
    if hasattr(est, "coef_"):  # local, signed contributions for linear model
        scaler = model[0]
        z = scaler.transform(x)[0]
        contrib = z * est.coef_[0]
        out["explanation"] = sorted(({"feature": f, "contribution": round(float(c), 3), "value": float(v)} for f, c, v in zip(bundle["features"], contrib, x[0])), key=lambda d: -abs(d["contribution"]))[:6]
    elif meta.get("feature_importance"):
        out["explanation"] = [{"feature": k, "global_importance": round(v, 3)} for k, v in sorted(meta["feature_importance"].items(), key=lambda kv: -kv[1])[:6]]
        out["explanation_note"] = "Global feature importances (tree model); not specific to this location."
    return out
