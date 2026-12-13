"""Cargo-priority allocation + capacity-constrained vehicle allocation (ALGORITHMS 13, 14).

Problem: multi-vehicle, multi-stop, capacitated, with stock limits, cargo compatibility, cold-chain,
vehicle road restrictions (via `leg_fn`) and range limits (via fuel feasibility). This is NP-hard in
general, so a documented *priority-ordered greedy heuristic with a second fill pass* is used. It is explainable
(every decision gets a reason) and is built so that it never delivers nothing when something is feasible:
demand is split across vehicles and partially fulfilled when capacity or stock is short.

Demand ordering key = priority_score (0..100, from village priority) + 8 * urgency (1..5) + deadline bonus."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

from app.logistics.fuel import check_range_feasibility

# Cargo that must not share a vehicle with others (simple, documented compatibility groups).
INCOMPATIBLE = [({"fuel", "chemicals", "fertilizer"}, {"food", "medicine", "drinking_water"})]
COLD_CHAIN_TYPES = {"medicine_cold", "vaccine"}


def compatible(types_a: set, new_type: str) -> bool:
    for g1, g2 in INCOMPATIBLE:
        if (new_type in g1 and types_a & g2) or (new_type in g2 and types_a & g1):
            return False
    return True


@dataclass
class VehicleState:
    v: dict
    remaining_kg: float
    types: set = field(default_factory=set)
    stops: list = field(default_factory=list)  # ordered village ids
    loads: list = field(default_factory=list)  # {village_id, cargo_type, quantity, weight_kg, need_id}
    km: float = 0.0


def _order_key(d: dict) -> float:
    bonus = 6.0 if d.get("deadline_soon") else 0.0
    return -(float(d.get("priority_score", 0)) + 8 * int(d.get("urgency", 3)) + bonus)


def _tour(vs: VehicleState, add_village: str, village_xy: dict, origin: tuple, leg_fn: Callable, return_required: bool):
    """Evaluate adding a stop. Returns (ok, total_km, reason). Nearest-insertion at end (simple, deterministic)."""
    seq = vs.stops + ([add_village] if add_village not in vs.stops else [])
    pts = [origin] + [village_xy[s] for s in seq] + ([origin] if return_required else [])
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        leg = leg_fn(vs.v, a, b)
        if not leg or not leg.get("feasible"):
            return False, None, (leg or {}).get("reason", "no usable route for this vehicle")
        total += leg["km"]
    return True, total, None


def allocate(demands: list[dict], inventory: list[dict], vehicles: list[dict], village_xy: dict, leg_fn: Callable,
             depot_xy: tuple | None = None, return_required: bool = True, terrain_class: str = "unknown",
             max_stops_per_vehicle: int = 4) -> dict:
    stock = {i["cargo_type"]: float(i.get("available_quantity", 0)) for i in inventory}
    inv_by_type = {i["cargo_type"]: i for i in inventory}
    vs_list = [VehicleState(v, float(v.get("capacity_kg", 0))) for v in vehicles]
    unmet, explain = [], []

    def vehicle_origin(vs: VehicleState):
        loc = vs.v.get("lat"), vs.v.get("lon")
        return depot_xy or (loc if None not in loc else None)

    def try_assign(d: dict, qty_wanted: float, inv: dict) -> tuple[float, list[str]]:
        """Assign up to qty_wanted of demand d. Returns (assigned_qty, reasons for any shortfall)."""
        reasons: list[str] = []
        assigned = 0.0
        unit_w = float(inv.get("unit_weight_kg") or 0)
        need_cold = bool(inv.get("cold_chain_required")) or d["cargo_type"] in COLD_CHAIN_TYPES
        divisible = bool(inv.get("divisible", False))
        vid = d["village_id"]
        cands = []
        for vs in vs_list:
            if vs.v.get("status") not in (None, "available", "assigned") or vs.v.get("availability") is False:
                continue
            origin = vehicle_origin(vs)
            if origin is None:
                reasons.append(f"{vs.v.get('vehicle_code')}: no known location/depot")
                continue
            if need_cold and not vs.v.get("cold_chain"):
                reasons.append(f"{vs.v.get('vehicle_code')}: no cold chain")
                continue
            if not compatible(vs.types, d["cargo_type"]):
                reasons.append(f"{vs.v.get('vehicle_code')}: cargo incompatible with load already on board")
                continue
            if vid not in vs.stops and len(vs.stops) >= max_stops_per_vehicle:
                reasons.append(f"{vs.v.get('vehicle_code')}: stop limit reached")
                continue
            if vs.remaining_kg < max(unit_w, 1e-9):
                continue
            ok, km, why = _tour(vs, vid, village_xy, origin, leg_fn, return_required)
            if not ok:
                reasons.append(f"{vs.v.get('vehicle_code')}: {why}")
                continue
            cargo_frac = 1 - vs.remaining_kg / max(1.0, float(vs.v.get("capacity_kg", 1)))
            rng = check_range_feasibility(vs.v, km, 0.0, terrain_class, cargo_frac)
            if rng.get("feasible") is False:
                reasons.append(f"{vs.v.get('vehicle_code')}: insufficient range (short by {rng.get('shortfall_km')} km)")
                continue
            if rng.get("feasible") is None:
                reasons.append(f"{vs.v.get('vehicle_code')}: range unknown - not assigned (cannot confirm feasibility)")
                continue
            cands.append((0 if vid in vs.stops else 1, km - (vs.km if vid in vs.stops else vs.km), -vs.remaining_kg, vs, km))
        cands.sort(key=lambda c: (c[0], c[1], c[2]))
        for _, _, _, vs, km in cands:
            if assigned >= qty_wanted - 1e-9:
                break
            fit = vs.remaining_kg / unit_w if unit_w > 0 else qty_wanted
            fit = fit if divisible else math.floor(fit + 1e-9)
            take = min(fit, qty_wanted - assigned)
            if take <= 0:
                continue
            w = take * unit_w
            vs.remaining_kg -= w
            vs.types.add(d["cargo_type"])
            if vid not in vs.stops:
                vs.stops.append(vid)
            vs.km = km
            vs.loads.append({"village_id": vid, "village_name": d.get("village_name"), "cargo_type": d["cargo_type"],
                             "quantity": take, "weight_kg": round(w, 2), "need_id": d.get("need_id")})
            assigned += take
        if assigned < qty_wanted - 1e-9 and not cands:
            reasons.append("no vehicle can serve this village with this cargo")
        elif assigned < qty_wanted - 1e-9:
            reasons.append("vehicle capacity exhausted")
        return assigned, reasons

    fulfilled: dict = {}
    ordered = sorted(demands, key=_order_key)
    for pass_no in (1, 2):
        for d in ordered:
            key = d.get("need_id") or (d["village_id"], d["cargo_type"])
            have = fulfilled.get(key, 0.0)
            remaining_need = float(d["quantity"]) - have
            if remaining_need <= 1e-9:
                continue
            inv = inv_by_type.get(d["cargo_type"])
            if not inv:
                if pass_no == 1:
                    explain.append(f"{d.get('village_name')}: no inventory record for '{d['cargo_type']}'.")
                continue
            can = min(remaining_need, stock.get(d["cargo_type"], 0.0))
            if can <= 1e-9:
                continue
            got, _ = try_assign(d, can, inv)
            if got > 0:
                stock[d["cargo_type"]] -= got
                fulfilled[key] = have + got
                explain.append(f"Pass {pass_no}: {got:g} x {d['cargo_type']} -> {d.get('village_name')} (priority {d.get('priority_score', 0):.0f}, urgency {d.get('urgency', 3)}).")

    total_w = sum(max(1.0, float(d.get("priority_score", 0)) + 8 * int(d.get("urgency", 3))) for d in demands) or 1.0
    penalty = 0.0
    for d in demands:
        key = d.get("need_id") or (d["village_id"], d["cargo_type"])
        got = fulfilled.get(key, 0.0)
        short = float(d["quantity"]) - got
        wgt = max(1.0, float(d.get("priority_score", 0)) + 8 * int(d.get("urgency", 3)))
        if short > 1e-9:
            unmet.append({"need_id": d.get("need_id"), "village_id": d["village_id"], "village_name": d.get("village_name"),
                          "cargo_type": d["cargo_type"], "requested": d["quantity"], "delivered": got, "unmet": round(short, 3),
                          "priority_score": d.get("priority_score"), "urgency": d.get("urgency")})
            penalty += wgt * (short / float(d["quantity"]))
    # attach shortfall reasons from vehicle-side diagnostics
    for u in unmet:
        u["reasons"] = _shortfall_reasons(u, stock, inv_by_type, vs_list)
    vehicles_out = [{"vehicle_id": vs.v["_id"], "vehicle_code": vs.v.get("vehicle_code"), "stops": vs.stops, "loads": vs.loads,
                     "load_kg": round(float(vs.v.get("capacity_kg", 0)) - vs.remaining_kg, 1), "capacity_kg": vs.v.get("capacity_kg"),
                     "tour_km": round(vs.km, 1)} for vs in vs_list if vs.loads]
    total_req = sum(float(d["quantity"]) for d in demands)
    total_del = sum(fulfilled.values())
    return {"vehicles": vehicles_out, "unmet": unmet, "unused_vehicles": [vs.v.get("vehicle_code") for vs in vs_list if not vs.loads],
            "fulfilment_pct": round(100 * total_del / total_req, 1) if total_req else None,
            "unmet_penalty": round(penalty, 2), "unmet_penalty_max": round(total_w, 1),
            "stock_remaining": {k: v for k, v in stock.items()}, "explanations": explain,
            "method": "priority-ordered greedy with two fill passes (heuristic; not proven optimal)"}


def _shortfall_reasons(u: dict, stock: dict, inv_by_type: dict, vs_list: list) -> list[str]:
    r = []
    if u["cargo_type"] not in inv_by_type:
        return ["no stock record for this cargo type"]
    if stock.get(u["cargo_type"], 0) <= 1e-9:
        r.append("stock exhausted")
    if not any(vs.remaining_kg >= float(inv_by_type[u["cargo_type"]].get("unit_weight_kg") or 0) for vs in vs_list):
        r.append("no vehicle capacity left")
    if not r:
        r.append("no vehicle could reach this village within range/road restrictions, or cargo compatibility blocked loading")
    return r
