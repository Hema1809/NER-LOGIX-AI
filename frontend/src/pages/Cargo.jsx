import Crud from "../components/Crud.jsx";
import { Badge, Sim } from "../components/ui.jsx";

const TYPES = ["medicine", "food", "drinking_water", "emergency_supplies", "construction_materials", "agricultural_supplies"];
export default function Cargo() {
  return (
    <Crud title="Cargo Management" subtitle="Stock available for allocation. Quantities are entered by logistics staff; nothing is pre-filled." endpoint="/cargo" perm="cargo.manage"
      columns={[
        { label: "Type", render: (r) => <>{r.cargo_type} <Sim show={r.is_simulation} /></> }, { label: "Label", render: (r) => r.label || "—" },
        { label: "Available", render: (r) => `${r.available_quantity} ${r.unit || ""}` }, { label: "Unit weight (kg)", render: (r) => r.unit_weight_kg ?? "—" },
        { label: "Priority", render: (r) => r.priority ? <Badge v={r.priority} /> : "—" }, { label: "Cold chain", render: (r) => (r.cold_chain_required ? "required" : "no") },
        { label: "Divisible", render: (r) => (r.divisible === false ? "no" : "yes") }, { label: "Storage", render: (r) => r.storage_requirements || "—" },
      ]}
      fields={[
        { k: "cargo_type", label: "Cargo type", type: "select", options: TYPES, required: true }, { k: "label", label: "Label" },
        { k: "available_quantity", label: "Available quantity", type: "number", required: true }, { k: "unit", label: "Unit (e.g. kg, boxes)" },
        { k: "unit_weight_kg", label: "Weight per unit (kg)", type: "number", required: true }, { k: "priority", label: "Priority", type: "select", options: ["low", "medium", "high", "critical"] },
        { k: "delivery_deadline", label: "Delivery deadline", type: "datetime" }, { k: "storage_requirements", label: "Storage requirements" },
        { k: "cold_chain_required", label: "Cold chain required", type: "check" }, { k: "divisible", label: "Can be split across vehicles", type: "check" },
      ]} />
  );
}
