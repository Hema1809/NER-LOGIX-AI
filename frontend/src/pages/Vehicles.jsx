import Crud from "../components/Crud.jsx";
import { Badge, Sim, Notice } from "../components/ui.jsx";

export default function Vehicles() {
  return (
    <Crud title="Vehicle Management" subtitle="Fleet records. Positions are last-known base locations entered by staff - no live tracking is integrated." endpoint="/vehicles" perm="vehicle.manage"
      extra={() => <Notice kind="info">Vehicle suitability and restrictions are used by routing and allocation: a vehicle is never assigned a road it cannot reasonably use.</Notice>}
      columns={[
        { label: "Code", render: (r) => <>{r.vehicle_code} <Sim show={r.is_simulation} /></> }, { label: "Type", key: "vehicle_type" }, { label: "Capacity (kg)", key: "capacity_kg" },
        { label: "Fuel", key: "fuel_type" }, { label: "Energy %", render: (r) => r.energy_level_pct ?? "unknown" }, { label: "Full range (km)", render: (r) => r.range_km_full ?? "unknown" },
        { label: "Status", render: (r) => <Badge v={r.status === "available" ? "available" : r.status === "on_delivery" ? "IN_PROGRESS" : "unknown"}>{r.status}</Badge> },
        { label: "Base", render: (r) => r.base_name || (r.lat != null ? `${r.lat}, ${r.lon}` : "—") }, { label: "Restrictions", render: (r) => (r.road_restrictions ? JSON.stringify(r.road_restrictions) : "none recorded") },
      ]}
      fields={[
        { k: "vehicle_code", label: "Vehicle code", required: true }, { k: "vehicle_type", label: "Type", type: "select", options: ["pickup", "light_truck", "truck", "tempo", "jeep_4x4", "van", "ev_van", "motorcycle", "tractor"], required: true },
        { k: "capacity_kg", label: "Capacity (kg)", type: "number", required: true }, { k: "gross_weight_t", label: "Gross weight (t)", type: "number" },
        { k: "fuel_type", label: "Fuel type", type: "select", options: ["diesel", "petrol", "cng", "electric"] }, { k: "energy_level_pct", label: "Fuel / battery level (%)", type: "number" },
        { k: "range_km_full", label: "Range on full tank/charge (km)", type: "number" }, { k: "status", label: "Status", type: "select", options: ["available", "on_delivery", "maintenance", "unavailable"] },
        { k: "cold_chain", label: "Cold chain capable", type: "check" }, { k: "lat", label: "Base latitude", type: "number" }, { k: "lon", label: "Base longitude", type: "number" }, { k: "base_name", label: "Base name" },
      ]} />
  );
}
