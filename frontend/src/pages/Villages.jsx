import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Badge, Loading, Sim, Empty } from "../components/ui.jsx";

const CARGO = ["medicine", "food", "drinking_water", "emergency_supplies", "construction_materials", "agricultural_supplies"];

export default function Villages() {
  const { can } = useAuth();
  const pri = useData(() => api.get("/villages/priorities"), []);
  const vill = useData(() => api.get("/villages"), []);
  const needs = useData(() => api.get("/needs"), []);
  const [tab, setTab] = useState("priority");
  const [v, setV] = useState({});
  const [n, setN] = useState({ urgency: 3 });
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const [open, setOpen] = useState(null);
  const submit = async (fn, ok, reset) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); reset(); pri.reload(); vill.reload(); needs.reload(); } catch (e) { setErr(e.message); } };
  const clean = (o) => Object.fromEntries(Object.entries(o).filter(([, x]) => x !== "" && x !== undefined));
  const names = Object.fromEntries(asList(vill.data).map((x) => [x.id, x.name]));
  return (
    <Page title="Village Prioritisation" subtitle="Explainable priority score. Unknown inputs are excluded and weights renormalised; population is only used when its source is recorded.">
      <div className="tabs">{[["priority", "Priorities"], ["villages", "Villages"], ["needs", "Needs"]].map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
      {tab === "priority" && (
        <Card title="Priority ranking (open needs)">
          {pri.loading && !pri.data ? <Loading /> : <Table rows={asList(pri.data)} rowKey={(r) => r.village_id} onRow={setOpen} columns={[
            { label: "#", render: (r) => asList(pri.data).indexOf(r) + 1 }, { label: "Village", render: (r) => r.village_name || names[r.village_id] || r.village_id },
            { label: "Score", render: (r) => <><b>{fmt.num(r.score)}</b><div className="pri-bar"><div style={{ width: `${Math.min(100, r.score)}%` }} /></div></> },
            { label: "Level", render: (r) => <Badge v={r.level} /> }, { label: "Access", render: (r) => r.access_status || "unknown" }, { label: "Weather", render: (r) => <Badge v={r.weather_level || "unknown"} /> },
          ]} empty="No villages with open needs." />}
        </Card>
      )}
      {open && (
        <Card title={`Why this score: ${open.village_name || open.village_id}`} right={<button className="btn sm" onClick={() => setOpen(null)}>Close</button>}>
          <pre style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>{JSON.stringify({ breakdown: open.breakdown, excluded_unknown: open.excluded, notes: open.notes ?? open.explanation }, null, 2)}</pre>
        </Card>
      )}
      {tab === "villages" && (
        <>
          {can("village.manage") && (
            <Card title="Add village">
              <div className="row">
                {[["name", "Name *"], ["state", "State"], ["district", "District"]].map(([k, l]) => <Field key={k} label={l}><input value={v[k] || ""} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>)}
                {[["lat", "Latitude *"], ["lon", "Longitude *"], ["population", "Population"]].map(([k, l]) => <Field key={k} label={l}><input type="number" step="any" value={v[k] ?? ""} onChange={(e) => setV({ ...v, [k]: e.target.value === "" ? "" : Number(e.target.value) })} /></Field>)}
                <Field label="Population source" hint="Required if population given (e.g. Census 2011)"><input value={v.population_source || ""} onChange={(e) => setV({ ...v, population_source: e.target.value })} /></Field>
                <Field label="Health facility in village?"><select value={v.has_health_facility === undefined ? "" : String(v.has_health_facility)} onChange={(e) => setV({ ...v, has_health_facility: e.target.value === "" ? undefined : e.target.value === "true" })}><option value="">unknown</option><option value="true">yes</option><option value="false">no</option></select></Field>
                <Field label="Alternative access?"><select value={v.has_alternative_access === undefined ? "" : String(v.has_alternative_access)} onChange={(e) => setV({ ...v, has_alternative_access: e.target.value === "" ? undefined : e.target.value === "true" })}><option value="">unknown</option><option value="true">yes</option><option value="false">no</option></select></Field>
              </div>
              <button className="btn primary" onClick={() => submit(() => api.post("/villages", clean(v)), "Village saved.", () => setV({}))}>Save village</button>
            </Card>
          )}
          <Card title="Villages"><Table rows={asList(vill.data)} columns={[
            { label: "Name", render: (r) => <>{r.name} <Sim show={r.is_simulation} /></> }, { label: "State", render: (r) => r.state || "—" }, { label: "District", render: (r) => r.district || "—" },
            { label: "Population", render: (r) => r.population == null ? <span className="muted">unknown</span> : <>{r.population} <span className="muted small">({r.population_source})</span></> },
            { label: "Health facility", render: (r) => r.has_health_facility == null ? "unknown" : r.has_health_facility ? "yes" : "no" },
          ]} /></Card>
        </>
      )}
      {tab === "needs" && (
        <>
          {can("village.manage") && (
            <Card title="Record a need">
              <div className="row">
                <Field label="Village *"><select value={n.village_id || ""} onChange={(e) => setN({ ...n, village_id: e.target.value })}><option value="">Select…</option>{asList(vill.data).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
                <Field label="Cargo type *"><select value={n.cargo_type || ""} onChange={(e) => setN({ ...n, cargo_type: e.target.value })}><option value="">Select…</option>{CARGO.map((c) => <option key={c}>{c}</option>)}</select></Field>
                <Field label="Quantity *"><input type="number" min="0" step="any" value={n.quantity ?? ""} onChange={(e) => setN({ ...n, quantity: e.target.value === "" ? "" : Number(e.target.value) })} /></Field>
                <Field label="Urgency (1-5) *"><input type="number" min="1" max="5" value={n.urgency} onChange={(e) => setN({ ...n, urgency: Number(e.target.value) })} /></Field>
              </div>
              <button className="btn primary" onClick={() => submit(() => api.post("/needs", clean(n)), "Need recorded.", () => setN({ urgency: 3 }))}>Save need</button>
            </Card>
          )}
          <Card title="Needs">{asList(needs.data).length === 0 ? <Empty text="No needs recorded." /> : <Table rows={asList(needs.data)} columns={[
            { label: "Village", render: (r) => names[r.village_id] || r.village_id }, { label: "Cargo", key: "cargo_type" }, { label: "Quantity", key: "quantity" }, { label: "Urgency", key: "urgency" }, { label: "Status", render: (r) => <Badge v={r.status} /> },
          ]} />}</Card>
        </>
      )}
    </Page>
  );
}
