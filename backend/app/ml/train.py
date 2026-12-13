"""Model training, validation, testing, comparison and persistence (ALGORITHM 4).

Honesty rules enforced in code:
  * refuses to train (InsufficientData) if positives/test positives are too few -> no fake model is produced;
  * temporal split (train < validation < test by date) plus spatial group CV (0.5 deg grid cells);
  * model chosen on VALIDATION PR-AUC, reported on untouched TEST; all numbers come from real data passed in;
  * metrics file records class ratio, split sizes and the caveats about pseudo-absences."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.core.errors import InsufficientData
from app.ml.features import FEATURES, validate_row

MIN_POSITIVES_TOTAL = 60
MIN_POSITIVES_EVAL = 8  # in each of validation and test


def candidate_models(seed: int = 42) -> dict:
    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")),
        "random_forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=3, class_weight="balanced_subsample", n_jobs=-1, random_state=seed),
        "gradient_boosting": GradientBoostingClassifier(n_estimators=200, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=seed),
    }


def _metrics(y, p, thr):
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    out = {"n": int(len(y)), "positives": int(y.sum()), "threshold": float(thr),
           "precision": float(precision_score(y, pred, zero_division=0)), "recall": float(recall_score(y, pred, zero_division=0)),
           "f1": float(f1_score(y, pred, zero_division=0)), "pr_auc": float(average_precision_score(y, p)),
           "roc_auc": float(roc_auc_score(y, p)) if len(set(y)) > 1 else None,
           "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
           "brier": float(brier_score_loss(y, p))}
    try:
        frac, mean_pred = calibration_curve(y, p, n_bins=5, strategy="quantile")
        out["calibration"] = {"mean_predicted": [float(x) for x in mean_pred], "fraction_positive": [float(x) for x in frac]}
    except ValueError:
        out["calibration"] = None
    return out


def best_f1_threshold(y, p) -> float:
    best, thr = -1.0, 0.5
    for t in np.unique(np.round(p, 4)):
        f = f1_score(y, (p >= t).astype(int), zero_division=0)
        if f > best:
            best, thr = f, float(t)
    return thr


def train_and_evaluate(frame: pd.DataFrame, out_dir: str | Path, seed: int = 42, data_provenance: dict | None = None) -> dict:
    """frame columns: FEATURES + label + event_day + latitude + longitude."""
    df = frame.copy()
    bad_mask = [bool(validate_row(r)) for r in df[FEATURES].to_dict("records")]
    dropped = int(sum(bad_mask))
    df = df[[not b for b in bad_mask]].sort_values("event_day").reset_index(drop=True)
    n_pos = int(df.label.sum())
    if n_pos < MIN_POSITIVES_TOTAL:
        raise InsufficientData(f"Only {n_pos} usable positive (reported-event) samples; at least {MIN_POSITIVES_TOTAL} are required. No model trained.")
    days = df.event_day
    q65, q80 = days.quantile(0.65), days.quantile(0.80)
    tr, va, te = df[days <= q65], df[(days > q65) & (days <= q80)], df[days > q80]
    for name, part in (("validation", va), ("test", te)):
        if int(part.label.sum()) < MIN_POSITIVES_EVAL or part.label.nunique() < 2:
            raise InsufficientData(f"{name} split has {int(part.label.sum())} positives (need >= {MIN_POSITIVES_EVAL} and both classes). No model trained.")
    if tr.label.nunique() < 2:
        raise InsufficientData("Training split has a single class. No model trained.")
    Xtr, ytr = tr[FEATURES].to_numpy(float), tr.label.to_numpy()
    Xva, yva = va[FEATURES].to_numpy(float), va.label.to_numpy()
    Xte, yte = te[FEATURES].to_numpy(float), te.label.to_numpy()

    results, fitted = {}, {}
    for name, model in candidate_models(seed).items():
        model.fit(Xtr, ytr)
        pva = model.predict_proba(Xva)[:, 1]
        thr = best_f1_threshold(yva, pva)
        results[name] = {"validation": _metrics(yva, pva, thr)}
        fitted[name] = (model, thr)
    best = max(results, key=lambda k: results[k]["validation"]["pr_auc"])
    model, thr = fitted[best]
    # spatial robustness: group CV over 0.5-degree cells on train+val (model re-fit per fold)
    trva = pd.concat([tr, va])
    groups = (np.floor(trva.latitude / 0.5).astype(int).astype(str) + "_" + np.floor(trva.longitude / 0.5).astype(int).astype(str)).to_numpy()
    spatial = None
    if len(set(groups)) >= 5:
        scores = []
        for a, b in GroupKFold(n_splits=min(5, len(set(groups)))).split(trva, groups=groups):
            ytr_f, yte_f = trva.label.to_numpy()[a], trva.label.to_numpy()[b]
            if len(set(ytr_f)) < 2 or yte_f.sum() == 0:
                continue
            m = candidate_models(seed)[best]
            m.fit(trva[FEATURES].to_numpy(float)[a], ytr_f)
            scores.append(average_precision_score(yte_f, m.predict_proba(trva[FEATURES].to_numpy(float)[b])[:, 1]))
        if scores:
            spatial = {"folds": len(scores), "pr_auc_mean": float(np.mean(scores)), "pr_auc_std": float(np.std(scores))}
    pte = model.predict_proba(Xte)[:, 1]
    test_metrics = _metrics(yte, pte, thr)
    for name, (m, t) in fitted.items():
        results[name]["test_all_models_for_reference"] = _metrics(yte, m.predict_proba(Xte)[:, 1], t)
    importances = None
    est = model[-1] if hasattr(model, "steps") else model
    if hasattr(est, "feature_importances_"):
        importances = dict(zip(FEATURES, map(float, est.feature_importances_)))
    elif hasattr(est, "coef_"):
        importances = dict(zip(FEATURES, map(float, est.coef_[0])))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    model_id = f"landslide-{best}-{stamp}"
    meta = {
        "model_id": model_id, "algorithm": best, "features": FEATURES, "threshold": thr, "created_at": stamp,
        "target": "reported rainfall-triggered landslide (NASA GLC) on target day within ~25 km vs background pseudo-absence location-days",
        "splits": {"train": [int(len(tr)), int(tr.label.sum())], "validation": [int(len(va)), int(va.label.sum())], "test": [int(len(te)), int(te.label.sum())],
                   "boundaries": {"train_until": str(q65.date()), "validation_until": str(q80.date())}},
        "dropped_invalid_rows": dropped, "comparison": results, "selected": best, "test_metrics": test_metrics,
        "spatial_group_cv": spatial, "feature_importance": importances, "provenance": data_provenance or {},
        "caveats": [
            "Labels are reported events only; absences are sampled background points, NOT confirmed non-events.",
            "Class balance is artificial, so outputs are relative likelihood scores, not calibrated real-world probabilities.",
            "Catalog has reporting/media bias; absence of a report does not mean no landslide occurred.",
            "Performance on the test period does not guarantee future or out-of-region performance.",
        ],
    }
    joblib.dump({"model": model, "features": FEATURES, "threshold": thr, "meta": meta}, out_dir / f"{model_id}.joblib")
    (out_dir / f"{model_id}.metrics.json").write_text(json.dumps(meta, indent=2))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(4, 4))
        if test_metrics.get("calibration"):
            ax.plot(test_metrics["calibration"]["mean_predicted"], test_metrics["calibration"]["fraction_positive"], marker="o")
        ax.plot([0, 1], [0, 1], "--", color="grey")
        ax.set_xlabel("mean predicted"); ax.set_ylabel("fraction positive"); ax.set_title(f"Calibration (test) - {best}")
        fig.tight_layout(); fig.savefig(out_dir / f"{model_id}.calibration.png", dpi=120); plt.close(fig)
    except Exception:  # noqa: BLE001
        pass
    return meta
