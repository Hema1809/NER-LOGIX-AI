"""Analytics datasets (Module 20) + CSV / PDF export. Every table is computed from stored application data."""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict

from app.core.errors import NotFound
from app.repositories import repo
from app.services import risk, roads
from app.services.masterdata import village_priorities
from app.utils.helpers import to_public, utcnow


def _t(title, columns, rows, note=None, chart=None):
    return {"title": title, "columns": columns, "rows": rows, "note": note, "chart": chart, "generated_at": utcnow().isoformat(), "row_count": len(rows)}


def incident_history():
    inc = repo("incidents").find({}, sort=[("created_at", -1)], limit=5000)
    rows = [[i["_id"][:8], i["incident_type"], i["status"], i.get("severity"), i.get("state") or "", i.get("report_count", 0), str(i.get("created_at", ""))[:19],
             str(i.get("verified_at") or "")[:19], "SIM" if i.get("is_simulation") else ""] for i in inc]
    c = Counter(i["status"] for i in inc)
    return _t("Incident history", ["id", "type", "status", "severity", "state", "reports", "created", "verified", "data"], rows,
              chart={"type": "bar", "labels": list(c), "values": list(c.values())})


def district_risk():
    by: dict = defaultdict(lambda: {"incidents": 0, "verified": 0, "historical": 0})
    for i in repo("incidents").find({}, limit=20000):
        k = (i.get("state") or "unknown", i.get("district") or "unknown")
        by[k]["incidents"] += 1
        by[k]["verified"] += i["status"] in ("VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "REOPENED", "CLEARED")
    for h in repo("historical_landslides").find({}, limit=50000):
        by[(h.get("state") or "unknown", h.get("district") or "unknown")]["historical"] += 1
    rows = [[s, d, v["incidents"], v["verified"], v["historical"]] for (s, d), v in sorted(by.items())]
    return _t("District-wise hazard counts", ["state", "district", "reported incidents", "verified+", "historical catalog events"], rows,
              note="Counts of REPORTED/CATALOGUED events only (reporting bias applies); not a calibrated district risk score.")


def weather_trends():
    rows = [[s["name"], str(s.get("fetched_at") or s.get("last_success_at"))[:16], s.get("temperature_c"), s.get("rain_past_24h_mm"), s.get("rain_next_24h_mm")]
            for s in repo("weather_snapshots").find({}, sort=[("created_at", -1)], limit=2000)]
    return _t("Weather snapshots (successful fetches)", ["location", "time", "temp C", "rain past 24h mm", "rain next 24h mm"], rows,
              note="Only successful readings are stored; failures never appear as zero.")


def village_priority():
    rows = [[p["name"], p["state"], p["score"], p["level"], p["open_need_count"], p.get("access_status"), ", ".join(p["unknown_components"])] for p in village_priorities(limit=2000)]
    return _t("Village prioritisation", ["village", "state", "score", "level", "open needs", "access", "unknown inputs"], rows,
              chart={"type": "bar", "labels": [r[0] for r in rows[:15]], "values": [r[2] for r in rows[:15]]})


def cargo_distribution():
    stock = [[c["cargo_type"], c["available_quantity"], c.get("unit_weight_kg"), "SIM" if c.get("is_simulation") else ""] for c in repo("cargo_inventory").find({}, limit=1000)]
    delivered: Counter = Counter()
    for p in repo("delivery_plans").find({"status": {"$in": ["COMPLETED", "CLOSED", "IN_PROGRESS"]}}, limit=5000):
        for d in p.get("progress", {}).get("delivered", []):
            for l in d["loads"]:
                delivered[l["cargo_type"]] += l["quantity"]
    rows = [[r[0], r[1], r[2], delivered.get(r[0], 0), r[3]] for r in stock]
    return _t("Cargo stock and delivered quantity", ["cargo type", "in stock", "unit kg", "delivered (recorded)", "data"], rows,
              chart={"type": "bar", "labels": [r[0] for r in rows], "values": [r[3] for r in rows]})


def vehicle_utilisation():
    trips = Counter()
    km = defaultdict(float)
    for p in repo("delivery_plans").find({"status": {"$in": ["COMPLETED", "CLOSED", "IN_PROGRESS"]}}, limit=5000):
        for r in p["routes"]:
            trips[r["vehicle_code"]] += 1
            km[r["vehicle_code"]] += r["total_km"]
    rows = [[v["vehicle_code"], v["vehicle_type"], v["capacity_kg"], v["status"], trips.get(v["vehicle_code"], 0), round(km.get(v["vehicle_code"], 0), 1)]
            for v in repo("vehicles").find({}, limit=1000)]
    return _t("Vehicle utilisation", ["vehicle", "type", "capacity kg", "status", "trips", "planned km"], rows)


def delivery_performance():
    rows = []
    for p in repo("delivery_plans").find({}, sort=[("created_at", -1)], limit=2000):
        fo = p.get("final_outcome") or {}
        rows.append([p["_id"][:8], p["version"], p["status"], (p.get("allocation") or {}).get("fulfilment_pct"), fo.get("planned_quantity", ""), fo.get("delivered_quantity", ""),
                     len((p.get("allocation") or {}).get("unmet", [])), "SIM" if p.get("is_simulation") else ""])
    return _t("Delivery performance", ["plan", "version", "status", "planned fulfilment %", "planned qty", "delivered qty", "unmet lines", "data"], rows)


def road_accessibility():
    s = roads.stats()
    rows = [[k, s[k]] for k in ("total", "open", "restricted", "closed", "unknown")]
    c = roads.connectivity_report()
    rows += [["components (mapped)", c["components_mapped"]], ["components after closures", c["components_after_closures"]]]
    return _t("Road accessibility", ["metric", "value"], rows, note="'open' means no active verified incident; unknown means never verified.",
              chart={"type": "bar", "labels": ["open", "restricted", "closed", "unknown"], "values": [s["open"], s["restricted"], s["closed"], s["unknown"]]})


def replanning_history():
    rows = []
    for p in repo("delivery_plans").find({"version": {"$gt": 1}}, sort=[("created_at", -1)], limit=2000):
        rows.append([p["_id"][:8], p.get("previous_plan_id", "")[:8], p["version"], p["status"], p.get("replan_reason"), len(p.get("changes_from_previous", [])),
                     (p.get("allocation") or {}).get("fulfilment_pct"), str(p.get("created_at"))[:19]])
    return _t("Replanning history", ["plan", "previous", "version", "status", "reason", "changes", "fulfilment %", "created"], rows)


def model_evaluation():
    m = risk.model_evaluation()
    if not m["available"]:
        return _t("ML model evaluation", ["info"], [[m["reason"]]])
    tm = m["metrics"]
    rows = [["model", m["model_id"]], ["algorithm", m["algorithm"]]] + [[k, round(tm[k], 4)] for k in ("precision", "recall", "f1", "pr_auc", "brier")]
    rows += [["confusion matrix (test)", str(tm["confusion_matrix"])], ["test split (n, positives)", str(m["splits"]["test"])]]
    rows += [[f"caveat {i + 1}", c] for i, c in enumerate(m["caveats"])]
    return _t("ML model evaluation", ["metric", "value"], rows, note="Metrics are from the held-out TEST period of the actual training data.")


DATASETS = {"incident_history": incident_history, "district_risk": district_risk, "weather_trends": weather_trends, "village_priority": village_priority,
            "cargo_distribution": cargo_distribution, "vehicle_utilisation": vehicle_utilisation, "delivery_performance": delivery_performance,
            "road_accessibility": road_accessibility, "replanning_history": replanning_history, "model_evaluation": model_evaluation}


def get(name: str) -> dict:
    if name not in DATASETS:
        raise NotFound(f"unknown report '{name}'. Available: {sorted(DATASETS)}")
    return to_public(DATASETS[name]())


def to_csv(name: str) -> bytes:
    d = get(name)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([d["title"]]); w.writerow([f"generated {d['generated_at']}"])
    w.writerow(d["columns"])
    for r in d["rows"]:
        w.writerow([("'" + str(c) if isinstance(c, str) and c[:1] in "=+-@" else c) for c in r])  # neutralise spreadsheet formula injection
    if d.get("note"):
        w.writerow([]); w.writerow(["Note", d["note"]])
    return buf.getvalue().encode("utf-8-sig")


def to_pdf(name: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    d = get(name)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=d["title"], leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    st = getSampleStyleSheet()
    cell = st["BodyText"].clone("cell", fontSize=7, leading=8.5)
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    el = [Paragraph(esc(d["title"]), st["Title"]),
          Paragraph(f"NER-LOGIX AI - academic decision-support prototype. Generated {esc(d['generated_at'][:19])} UTC from stored application data. {d['row_count']} rows.", st["Normal"]), Spacer(1, 8)]
    data = [[Paragraph(f"<b>{esc(c)}</b>", cell) for c in d["columns"]]] + [[Paragraph(esc(c), cell) for c in r] for r in d["rows"][:400]]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f0fb")), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el.append(t)
    if len(d["rows"]) > 400:
        el.append(Paragraph(f"Showing first 400 of {len(d['rows'])} rows; use CSV for the full table.", st["Italic"]))
    if d.get("note"):
        el += [Spacer(1, 8), Paragraph("Note: " + esc(d["note"]), st["Italic"])]
    doc.build(el)
    return buf.getvalue()
