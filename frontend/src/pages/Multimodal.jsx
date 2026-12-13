import { useState } from "react";
import { api } from "../lib/api.js";
import { useData, asList } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Badge, Disclaimer, Table } from "../components/ui.jsx";

export default function Multimodal() {
  const villages = useData(() => api.get("/villages"), []);
  const vehicles = useData(() => api.get("/vehicles"), []);
  const [f, setF] = useState({ cargo_weight_kg: 200, urgency: 3, terrain_class: "unknown", air_support_configured: false });
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const set = (k, num) => (e) => setF({ ...f, [k]: num ? (e.target.value === "" ? undefined : Number(e.target.value)) : e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const run = async () => { setErr(null); setRes(null); try { const b = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== "" && v !== undefined)); setRes(await api.post("/multimodal/assess", b)); } catch (e) { setErr(e.message); } };
  return (
    <Page title="Multimodal Logistics" subtitle="Road, road + porter last-mile, configured alternatives, and air-support candidacy. Assessments are screening only.">
      <Card title="Scenario">
        <div className="row">
          <Field label="Cargo weight (kg) *"><input type="number" min="1" value={f.cargo_weight_kg ?? ""} onChange={set("cargo_weight_kg", true)} /></Field>
          <Field label="Urgency (1-5) *"><input type="number" min="1" max="5" value={f.urgency ?? ""} onChange={set("urgency", true)} /></Field>
          <Field label="Destination village"><select value={f.village_id || ""} onChange={set("village_id")}><option value="">(none)</option>{asList(villages.data).map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></Field>
          <Field label="Vehicle"><select value={f.vehicle_id || ""} onChange={set("vehicle_id")}><option value="">(none)</option>{asList(vehicles.data).map((v) => <option key={v.id} value={v.id}>{v.vehicle_code}</option>)}</select></Field>
          <Field label="Origin latitude" hint="needed with a village"><input type="number" step="any" value={f.origin_lat ?? ""} onChange={set("origin_lat", true)} /></Field>
          <Field label="Origin longitude"><input type="number" step="any" value={f.origin_lon ?? ""} onChange={set("origin_lon", true)} /></Field>
          <Field label="Last-mile distance (km)" hint="from road-head, if known"><input type="number" min="0" step="any" value={f.last_mile_km ?? ""} onChange={set("last_mile_km", true)} /></Field>
          <Field label="Terrain class"><select value={f.terrain_class} onChange={set("terrain_class")}>{["unknown", "plains", "foothills", "hilly", "mountainous", "steep_mountainous"].map((t) => <option key={t}>{t}</option>)}</select></Field>
          <Field label="Porters available"><input type="number" min="0" value={f.porters_available ?? ""} onChange={set("porters_available", true)} /></Field>
        </div>
        <label className="layer-row"><input type="checkbox" checked={f.air_support_configured} onChange={set("air_support_configured")} /> An air-support arrangement is configured by the operator</label>
        <button className="btn primary" onClick={run}>Assess options</button>
      </Card>
      <ErrorBox error={err} />
      {res && (
        <Card title="Options">
          {res.suggested && <Notice kind="info">Suggested screening order: <b>{Array.isArray(res.suggested) ? res.suggested.join(" → ") : String(res.suggested)}</b></Notice>}
          <Table rows={res.options || []} rowKey={(r) => r.mode} columns={[
            { label: "Mode", key: "mode" }, { label: "Feasible", render: (r) => <Badge v={r.feasible ? "available" : "unavailable"}>{r.feasible ? "candidate" : "not feasible"}</Badge> },
            { label: "Time (h)", render: (r) => r.time_h ?? "—" }, { label: "Notes", render: (r) => [...(r.notes || []), ...(r.reasons || []), r.note].filter(Boolean).join(" · ") || "—" },
          ]} />
          {res.vehicle_suitability && <p className="small">Vehicle suitability: <Badge v={res.vehicle_suitability.suitable ? "available" : "unavailable"}>{res.vehicle_suitability.suitable ? "suitable" : "not suitable"}</Badge> {(res.vehicle_suitability.reasons || []).join("; ")}</p>}
          <Disclaimer text={res.disclaimer} />
        </Card>
      )}
    </Page>
  );
}
