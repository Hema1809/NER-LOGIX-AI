import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Badge, Loading, Sim, Disclaimer } from "../components/ui.jsx";
import MapView from "../components/MapView.jsx";

const COLORS = ["#2563eb", "#7c3aed", "#0d9488", "#d97706", "#be185d"];

export default function Plans() {
  const { can } = useAuth();
  const list = useData(() => api.get("/plans"), []);
  const pending = useData(() => api.get("/replanning/pending"), []);
  const vehicles = useData(() => api.get("/vehicles"), []);
  const [sel, setSel] = useState(null);
  const [note, setNote] = useState("");
  const [vsel, setVsel] = useState([]);
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const refresh = () => { list.reload(); pending.reload(); };
  const create = async () => {
    setErr(null); setMsg(null);
    try { const p = await api.post("/plans", { note: note || null, vehicle_ids: vsel.length ? vsel : null }); setMsg(`Plan created (${p.status}). Review it, then have an authorised approver approve it.`); setSel(p.id); refresh(); }
    catch (e) { setErr(e.message); }
  };
  const need = asList(pending.data);
  return (
    <Page title="Delivery Plans & Dynamic Replanning" subtitle="Allocate → route → approve → dispatch → deliver → (replan) → close. A revised plan always needs a fresh approval.">
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
      {need.length > 0 && <Notice kind="warn"><b>{need.length} plan(s) need review:</b> {need.map((p) => <button key={p.id} className="btn sm" style={{ marginLeft: 6 }} onClick={() => setSel(p.id)}>{p.id.slice(-6)} · {p.status}</button>)}</Notice>}
      {can("plan.create") && (
        <Card title="Generate a plan">
          <p className="muted small">Uses current open village needs, cargo stock, available vehicles, road status and weather. Nothing is delivered until the plan is approved and dispatched.</p>
          <Field label="Vehicles (none selected = all available)"><select multiple size={Math.min(5, Math.max(2, asList(vehicles.data).length))} value={vsel} onChange={(e) => setVsel([...e.target.selectedOptions].map((o) => o.value))}>{asList(vehicles.data).filter((v) => v.status === "available").map((v) => <option key={v.id} value={v.id}>{v.vehicle_code} · {v.vehicle_type} · {v.capacity_kg} kg</option>)}</select></Field>
          <Field label="Note"><input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <button className="btn primary" onClick={create}>Generate plan</button>
        </Card>
      )}
      <Card title="Plans">
        {list.loading && !list.data ? <Loading /> : <Table rows={asList(list.data)} onRow={(r) => setSel(r.id)} columns={[
          { label: "Plan", render: (r) => <>…{r.id.slice(-6)} <Sim show={r.is_simulation} /></> }, { label: "Version", key: "version" }, { label: "Status", render: (r) => <Badge v={r.status} /> },
          { label: "Fulfilment", render: (r) => (r.fulfilment_pct == null ? "—" : `${fmt.num(r.fulfilment_pct, 0)}%`) }, { label: "Vehicles", key: "vehicles" }, { label: "Unmet lines", key: "unmet_lines" },
          { label: "Created", render: (r) => `${r.created_by_username || ""} · ${fmt.dt(r.created_at)}` },
        ]} empty="No plans yet." />}
      </Card>
      {sel && <PlanDetail id={sel} onClose={() => setSel(null)} onChange={refresh} setErr={setErr} />}
    </Page>
  );
}

function PlanDetail({ id, onClose, onChange, setErr }) {
  const { can } = useAuth();
  const plan = useData(() => api.get(`/plans/${id}`), [id]);
  const lin = useData(() => api.get(`/plans/${id}/lineage`), [id]);
  const [text, setText] = useState("");
  const [msg, setMsg] = useState(null);
  const p = plan.data;
  const act = async (fn, ok) => { setErr(null); setMsg(null); try { const r = await fn(); setMsg(ok); setText(""); await plan.reload(); await lin.reload(); onChange(); return r; } catch (e) { setMsg(null); setErr(e.message); } };
  if (!p) return <Card title="Plan"><Loading /></Card>;
  const lines = [];
  (p.routes || []).forEach((r, i) => (r.legs || []).forEach((l) => l.coordinates?.length && lines.push({ coords: l.coordinates.map((c) => [c[0], c[1]]), color: COLORS[i % COLORS.length], dashed: p.status !== "IN_PROGRESS", label: `${r.vehicle_code}: ${l.from} → ${l.to} (${l.km} km). Route is not certified safe.` })));
  const st = p.status;
  const a = p.allocation || {};
  const firstStop = (r) => (r.stops || [])[0];
  return (
    <Card title={<>Plan …{id.slice(-6)} v{p.version} <Badge v={st} /> <Sim show={p.is_simulation} /></>} right={<button className="btn sm" onClick={onClose}>Close panel</button>}>
      {msg && <Notice kind="ok">{msg}</Notice>}
      {st === "REPLAN_REQUIRED" || st === "STOPPED_FOR_REVIEW" ? <Notice kind="warn">This plan is affected by a disruption{p.disruption?.reason ? `: ${p.disruption.reason}` : ""}. Review and generate a revised plan.</Notice> : null}
      <dl className="kv">
        <dt>Fulfilment</dt><dd>{fmt.num(a.fulfilment_pct, 1)}% of requested quantity (weighted) · unmet penalty {a.unmet_penalty}</dd>
        <dt>Approved by</dt><dd>{p.approved_by || "not approved"} {p.approved_at && `· ${fmt.dt(p.approved_at)}`}</dd>
        <dt>Depot</dt><dd>{p.depot?.name} ({fmt.num(p.depot?.lat, 4)}, {fmt.num(p.depot?.lon, 4)})</dd>
      </dl>
      {(p.warnings || []).map((w, i) => <Notice key={i} kind="warn">{w}</Notice>)}
      {lines.length > 0 && <MapView routes={lines} height={340} fitTo={lines.flatMap((l) => l.coords)} />}
      <h4>Vehicles & routes</h4>
      <Table rows={p.routes || []} rowKey={(r) => r.vehicle_id} columns={[
        { label: "Vehicle", render: (r) => `${r.vehicle_code} (${r.vehicle_type})` }, { label: "Stops", render: (r) => (r.stops || []).map((s) => s.name).join(" → ") || "—" },
        { label: "km", key: "total_km" }, { label: "Hours", key: "total_time_h" }, { label: "Load", render: (r) => `${fmt.num(r.load_kg, 0)} / ${fmt.num(r.capacity_kg, 0)} kg` },
        { label: "Range check", render: (r) => <Badge v={r.range_check?.feasible === false ? "high" : r.range_check?.feasible ? "available" : "unknown"}>{r.range_check?.feasible === false ? "insufficient" : r.range_check?.feasible ? "ok (with reserve)" : "unknown"}</Badge> },
      ]} empty="No vehicle routes in this plan." />
      <h4>Unmet demand (transparent)</h4>
      <Table rows={a.unmet || []} rowKey={(r, i) => i} columns={[{ label: "Village", render: (r) => r.village_name || r.village_id }, { label: "Cargo", key: "cargo_type" }, { label: "Requested", key: "requested" }, { label: "Delivered", key: "delivered" }, { label: "Unmet", key: "unmet" }, { label: "Why", render: (r) => (r.reasons || []).join("; ") || "—" }]} empty="All requested quantities are allocated." />
      {(p.multimodal || []).length > 0 && <><h4>Multimodal candidates for unmet lines</h4>{p.multimodal.map((m, i) => <div key={i} className="small">• {m.village_name} / {m.cargo_type}: {(m.assessment?.options || []).filter((o) => o.feasible).map((o) => o.mode).join(", ") || "no feasible mode identified"}</div>)}</>}
      {(a.explanations || a.explain || []).length > 0 && <><h4>Allocation explanation</h4>{(a.explanations || a.explain).slice(0, 15).map((x, i) => <div key={i} className="small">• {typeof x === "string" ? x : JSON.stringify(x)}</div>)}</>}

      <h4>Actions</h4>
      <Field label="Remarks / reason / outcome"><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Required for reject, cancel, replan and close" /></Field>
      <div className="actions">
        {st === "PENDING_APPROVAL" && can("plan.approve") && <>
          <button className="btn primary" onClick={() => act(() => api.post(`/plans/${id}/approve`, { approve: true, remarks: text || null }), "Plan approved.")}>Approve</button>
          <button className="btn danger" disabled={text.length < 3} onClick={() => act(() => api.post(`/plans/${id}/approve`, { approve: false, remarks: text }), "Plan rejected.")}>Reject</button></>}
        {st === "PENDING_APPROVAL" && !can("plan.approve") && <span className="muted small">Waiting for an approver (Operations Manager or Administrator). You cannot approve a plan you created.</span>}
        {(st === "APPROVED") && <button className="btn primary" onClick={() => act(() => api.post(`/plans/${id}/dispatch`), "Dispatched; stock reserved.")}>Dispatch</button>}
        {st === "IN_PROGRESS" && (p.routes || []).map((r) => firstStop(r) && (r.stops || []).filter((s) => !(p.progress?.delivered || []).some((d) => d.vehicle_id === r.vehicle_id && d.village_id === s.village_id)).slice(0, 1).map((s) => (
          <button key={r.vehicle_id + s.village_id} className="btn" onClick={() => act(() => api.post(`/plans/${id}/deliver`, { vehicle_id: r.vehicle_id, village_id: s.village_id, note: text || null }), `Delivery recorded at ${s.name}.`)}>Record delivery: {r.vehicle_code} → {s.name}</button>)))}
        {st === "COMPLETED" && <button className="btn primary" disabled={text.length < 5} onClick={() => act(() => api.post(`/plans/${id}/close`, { outcome: text }), "Plan closed.")}>Close with outcome</button>}
        {["IN_PROGRESS", "APPROVED", "PENDING_APPROVAL", "REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"].includes(st) && can("replan.run") && <button className="btn" onClick={() => act(() => api.post(`/plans/${id}/replan`, { reason: text || "Operator-requested re-assessment" }), "Revised plan generated (version +1). It needs approval.")}>Replan</button>}
        {["PENDING_APPROVAL", "APPROVED", "REPLAN_REQUIRED", "STOPPED_FOR_REVIEW"].includes(st) && <button className="btn danger" disabled={text.length < 3} onClick={() => act(() => api.post(`/plans/${id}/cancel`, { reason: text }), "Plan cancelled; stock returned.")}>Cancel</button>}
      </div>
      <h4>Version history & approvals</h4>
      {lin.loading ? <Loading /> : (
        <ul className="timeline">{asList(lin.data).map((v) => (
          <li key={v.plan_id}><b>v{v.version}</b> <Badge v={v.status} /> {v.fulfilment_pct != null && <span className="muted small">fulfilment {fmt.num(v.fulfilment_pct, 0)}%</span>}
            {v.reason && <div className="small">Reason: {v.reason}</div>}
            {(v.changes || []).map((c, i) => <div key={i} className="small muted">• {c.type}: {c.vehicle || ""} {c.reason || ""}</div>)}
            {(v.approvals || []).map((x, i) => <div key={i} className="small">{x.decision} by {x.by_username} · {fmt.dt(x.at)} {x.remarks && `— ${x.remarks}`}</div>)}
          </li>))}</ul>
      )}
      <Disclaimer text="Plans are decision support. Route risk is estimated from available data and is not a guarantee of safety. Confirm conditions with local authorities before dispatch." />
    </Card>
  );
}
