import numpy as np
import pandas as pd
import pytest

from app.algorithms.severity import assess_incident_severity
from app.core.errors import Conflict, InsufficientData
from app.gis.geo import haversine_km, in_ne_bbox, point_polyline_distance_km, STATE_CAPITALS
from app.gis.terrain import classify_terrain, grid_summary, horn_slope_deg, terrain_vulnerability
from app.ml.dataset import add_prior_event_counts, build_labelled_frame, clean_nasa_glc, sample_pseudo_absences
from app.ml.features import FEATURES, validate_row
from app.ml.predict import load_bundle, predict_row
from app.ml.train import train_and_evaluate
from app.repositories import repo
from app.routing.association import assess_road_accessibility, associate_incident
from app.security.passwords import hash_password, password_problems, verify_password
from app.security.permissions import ROLE_PERMS, has_perm
from conftest import grid_segments


# ---- geo / terrain ----------------------------------------------------------------
def test_haversine_known_distance():
    assert abs(haversine_km(0, 0, 1, 0) - 111.19) < 0.3  # 1 degree of latitude
    assert abs(haversine_km(0, 0, 0, 1) - 111.19) < 0.3  # 1 degree of longitude at the equator
    assert haversine_km(25, 91, 25, 91) == 0
    # Guwahati -> Shillong straight-line is ~65 km (road distance is longer, ~100 km)
    assert 60 < haversine_km(26.1445, 91.7362, 25.5788, 91.8933) < 70


def test_all_eight_capitals_inside_ne_bbox():
    assert len(STATE_CAPITALS) == 8 and all(in_ne_bbox(c[3], c[4]) for c in STATE_CAPITALS)


def test_point_polyline_distance():
    d = point_polyline_distance_km(25.001, 91.005, [(25.0, 91.0), (25.0, 91.01)])
    assert 0.10 < d < 0.12


def test_horn_slope_on_known_plane():
    # plane rising 1 m per 10 m cell eastward -> slope = atan(0.1) = 5.71 deg
    dem = np.tile(np.arange(5) * 1.0, (5, 1))
    s = horn_slope_deg(dem, 10.0, 10.0)
    assert np.isnan(s[0, 0]) and abs(s[2, 2] - 5.7106) < 0.01


def test_flat_dem_zero_slope_and_summary():
    dem = np.full((6, 6), 100.0)
    assert horn_slope_deg(dem, 30, 30)[2, 2] == 0
    assert grid_summary(dem, 30, 30)["steep_fraction"] == 0


def test_terrain_classification_unknown_not_guessed():
    assert classify_terrain(None, 10) == "unknown"
    assert classify_terrain(1200, None) == "unknown"
    assert classify_terrain(1200, 30.0) == "steep_mountain"
    assert terrain_vulnerability(None)["level"] == "unknown"
    assert terrain_vulnerability(38)["level"] == "high"


# ---- severity / association / accessibility -------------------------------------------
def test_severity_increases_with_blockage_and_no_alternative():
    base = assess_incident_severity("landslide", "medium")
    worse = assess_incident_severity("landslide", "high", "primary", True, alternative_exists=False, rainfall_risk_level="critical")
    assert worse["severity"] > base["severity"] and worse["severity"] <= 5 and worse["explanation"]


def test_association_high_confidence_but_still_needs_confirmation_note():
    out = associate_incident(25.00005, 91.005, "landslide", grid_segments())
    assert out["candidates"][0]["segment_id"] == "s1" and out["auto_suggest"] == "s1"
    assert "reviewer must confirm" in out["note"]


def test_association_far_incident_needs_human_review():
    out = associate_incident(25.5, 91.5, "landslide", grid_segments())
    assert out["candidates"] == [] and out["needs_human_review"] and out["auto_suggest"] is None


def test_association_ambiguous_junction_not_auto():
    out = associate_incident(25.0, 91.0, "landslide", grid_segments())  # node A: touches s1 and s3 equally
    assert out["ambiguous"] and out["auto_suggest"] is None and out["needs_human_review"]


def test_rejected_and_duplicate_incidents_never_close_roads():
    seg = {"_id": "s1", "status": "open"}
    inc = lambda st: {"_id": "i", "status": st, "incident_type": "landslide"}
    for st in ("REJECTED", "DUPLICATE", "UNVERIFIED", "REPORTED", "UNDER_REVIEW", "CLEARED", "ARCHIVED"):
        assert assess_road_accessibility(seg, [inc(st)], [])["status"] != "closed"
    assert assess_road_accessibility(seg, [inc("VERIFIED")], [])["status"] == "closed"
    assert assess_road_accessibility(seg, [inc("PARTIALLY_OPEN")], [])["status"] == "restricted"


def test_unverified_reports_only_flag_caution():
    out = assess_road_accessibility({"_id": "s", "status": "open", "status_verified_at": "x"}, [], [{"_id": "r1"}])
    assert out["status"] == "open" and out["caution"] is True


def test_unverified_unknown_road_stays_unknown():
    assert assess_road_accessibility({"_id": "s", "status": "unknown"}, [], [])["status"] == "unknown"


# ---- ML (SYNTHETIC data used ONLY inside unit tests to exercise the code path) --------------
def _synthetic_frame(n_pos=150, seed=0):
    rng = np.random.default_rng(seed)
    n = n_pos * 4
    label = np.array([1] * n_pos + [0] * (n - n_pos))
    rain = np.where(label == 1, rng.gamma(4, 18, n), rng.gamma(1.2, 8, n))
    df = pd.DataFrame({
        "rain_1d": rain * 0.4, "rain_3d": rain * 0.8, "rain_7d": rain * 1.2, "rain_14d": rain * 1.6, "rain_30d": rain * 2.4,
        "rain_forecast_24h": rain * 0.5, "elevation_m": rng.uniform(100, 2500, n), "slope_deg": np.where(label == 1, rng.uniform(15, 40, n), rng.uniform(0, 30, n)),
        "month_sin": rng.uniform(-1, 1, n), "month_cos": rng.uniform(-1, 1, n), "hist_events_25km": rng.poisson(2, n),
        "label": label, "latitude": rng.uniform(24, 28, n), "longitude": rng.uniform(89, 95, n),
        "event_day": pd.Timestamp("2010-01-01") + pd.to_timedelta(rng.integers(0, 3000, n), unit="D"),
    })
    return df


def test_training_refuses_with_too_few_positives(tmp_path):
    with pytest.raises(InsufficientData):
        train_and_evaluate(_synthetic_frame(n_pos=20), tmp_path)


def test_training_pipeline_runs_and_persists(tmp_path):
    meta = train_and_evaluate(_synthetic_frame(), tmp_path, data_provenance={"note": "SYNTHETIC unit-test data"})
    assert meta["selected"] in meta["comparison"]
    for k in ("precision", "recall", "f1", "pr_auc", "confusion_matrix", "calibration"):
        assert k in meta["test_metrics"]
    assert set(meta["comparison"]) == {"logistic_regression", "random_forest", "gradient_boosting"}
    assert meta["splits"]["train"][0] > meta["splits"]["test"][0]
    bundle = load_bundle(next(tmp_path.glob("*.joblib")))
    row = {f: 10.0 for f in FEATURES}
    row.update(slope_deg=20.0, month_sin=0.0, month_cos=1.0)
    out = predict_row(bundle, row)
    assert 0 <= out["probability"] <= 1 and out["kind"] == "ml_prediction" and out["caveats"]


def test_prediction_refuses_missing_features_not_zero_fill(tmp_path):
    train_and_evaluate(_synthetic_frame(), tmp_path)
    bundle = load_bundle(next(tmp_path.glob("*.joblib")))
    row = {f: 5.0 for f in FEATURES}
    row["rain_7d"] = None
    with pytest.raises(InsufficientData):
        predict_row(bundle, row)
    assert "missing rain_7d" in validate_row(row)


def test_temporal_split_has_no_future_leakage(tmp_path):
    meta = train_and_evaluate(_synthetic_frame(), tmp_path)
    b = meta["splits"]["boundaries"]
    assert b["train_until"] < b["validation_until"]


def test_clean_glc_filters_region_trigger_accuracy_duplicates():
    raw = pd.DataFrame({
        "event_date": ["2012-07-01", "2012-07-01", "2012-07-02", "2013-01-01", None],
        "latitude": [26.0, 26.0, 40.0, 25.0, 25.0], "longitude": [92.0, 92.0, 92.0, 91.0, 91.0],
        "landslide_trigger": ["downpour", "downpour", "downpour", "earthquake", "rain"],
        "location_accuracy": ["5km", "5km", "5km", "exact", "exact"],
    })
    clean, rep = clean_nasa_glc(raw)
    assert len(clean) == 1
    assert rep["dropped_outside_ne_bbox"] == 1 and rep["dropped_non_rain_trigger"] == 1 and rep["dropped_duplicates"] == 1 and rep["dropped_missing_core_fields"] == 1


def test_pseudo_absences_avoid_events_and_prior_counts_are_leakage_safe():
    ev = pd.DataFrame({"latitude": [26.0, 26.01, 25.0], "longitude": [92.0, 92.0, 91.0],
                       "event_day": pd.to_datetime(["2012-07-01", "2012-07-05", "2012-08-01"])})
    ab = sample_pseudo_absences(ev, n_per_event=5, seed=1)
    assert (ab.label == 0).all() and len(ab) > 0
    fr = add_prior_event_counts(build_labelled_frame(ev, ab), ev)
    first = fr[(fr.label == 1) & (fr.event_day == pd.Timestamp("2012-07-01"))]
    assert int(first.hist_events_25km.iloc[0]) == 0  # nothing strictly earlier
    second = fr[(fr.label == 1) & (fr.event_day == pd.Timestamp("2012-07-05"))]
    assert int(second.hist_events_25km.iloc[0]) == 1


# ---- security --------------------------------------------------------------------
def test_password_hash_roundtrip_and_salting():
    h1, h2 = hash_password("Correct-Horse-9"), hash_password("Correct-Horse-9")
    assert h1 != h2 and verify_password("Correct-Horse-9", h1) and not verify_password("wrong", h1)
    assert "Correct" not in h1
    assert not verify_password("x", "garbage")


def test_password_policy():
    assert password_problems("short") and not password_problems("LongEnough123")


def test_permissions_matrix_separation_of_duties():
    assert has_perm("incident_verifier", "incident.verify") and has_perm("admin", "incident.verify")
    assert not has_perm("field_officer", "incident.verify") and not has_perm("viewer", "report.create")
    assert not has_perm("logistics_coordinator", "plan.approve") and has_perm("operations_manager", "plan.approve")
    assert not has_perm("operations_manager", "user.manage") and has_perm("admin", "user.manage")
    assert not has_perm("nonsense", "view")
    assert set(ROLE_PERMS) == {"admin", "operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer"}


# ---- db layer ----------------------------------------------------------------
def test_repository_crud_and_duplicate_key():
    r = repo("vehicles")
    d = r.insert({"vehicle_code": "X1", "vehicle_type": "truck", "capacity_kg": 100})
    assert r.get(d["_id"])["vehicle_code"] == "X1" and r.count() == 1
    r.update(d["_id"], {"capacity_kg": 200})
    assert r.get(d["_id"])["capacity_kg"] == 200 and "updated_at" in r.get(d["_id"])
    with pytest.raises(Conflict):
        r.insert({"_id": d["_id"], "vehicle_code": "X1"})
    assert r.delete(d["_id"]) and r.count() == 0


def test_memory_query_operators():
    r = repo("incidents")
    for i, st in enumerate(["VERIFIED", "REJECTED", "ACTIVE"]):
        r.insert({"status": st, "n": i, "incident_type": "landslide"})
    assert r.count({"status": {"$in": ["VERIFIED", "ACTIVE"]}}) == 2
    assert r.count({"n": {"$gte": 1}}) == 2
    assert [d["n"] for d in r.find({}, sort=[("n", -1)])] == [2, 1, 0]


def test_ml_live_features_use_complete_calendar_days_only():
    from app.services.risk import _rain_days
    rd = {"daily_precip": [{"date": f"2026-07-{d:02d}", "mm": 2.0} for d in range(1, 10)]}
    assert _rain_days(rd, 3) == 6.0 and _rain_days(rd, 9) == 18.0
    assert _rain_days(rd, 30) is None  # not enough history -> unavailable, never summed partially
    rd["daily_precip"][-1]["mm"] = None
    assert _rain_days(rd, 3) is None


def test_ml_features_refuse_when_terrain_missing():
    from app.services.risk import build_features
    loc = {"location_id": "x", "lat": 25.5, "lon": 91.9}
    feats, problems = build_features(loc, {"status": "fresh", "rain_next_24h_mm": 3.0, "daily_precip": []})
    assert feats is None and any("terrain" in p for p in problems) and any("rain_30d" in p for p in problems)


def test_nearest_node_matches_brute_force():
    import random
    from app.routing.graph import RoadGraph
    random.seed(3)
    g = RoadGraph()
    for i in range(3000):
        g.nodes[str(i)] = (random.uniform(24, 28), random.uniform(89, 95))
    for _ in range(100):
        la, lo = random.uniform(24, 28), random.uniform(89, 95)
        n, d = g.nearest_node(la, lo, max_km=80)
        bf = min(haversine_km(la, lo, *v) for v in g.nodes.values())
        if bf <= 80:
            assert n is not None and abs(d - bf) < 1e-9
