import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Badge, Loading, Sim } from "../components/ui.jsx";

export default function FuelEv() {
  const { can, user } = useAuth();
  const [kind, setKind] = useState("");
  const list = useData(() => api.get("/facilities", { kind }), [kind]);
  const [f, setF] = useState({ kind: "fuel" });
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const run = async (fn, ok) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); list.reload(); } catch (e) { setErr(e.message); } };
  const report = (r, status, verified) => run(() => api.post(`/facilities/${r.id}/availability`, { kind: r.kind, status, verified, note: null }), "Availability recorded.");
  void user;
  return (
    <Page title="Fuel & EV Facilities" subtitle="Mapped facilities are NOT assumed to have fuel or charging available. Only recently verified availability counts in feasibility checks.">
      <Notice kind="warn">Provenance matters: <b>mapped</b> (OSM) → <b>user reported</b> → <b>verified</b>. Current availability is "unknown" until someone confirms it.</Notice>
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
      <Card title="Facilities" right={<select value={kind} onChange={(e) => setKind(e.target.value)} style={{ width: 140 }}><option value="">All</option><option value="fuel">Fuel</option><option value="ev">EV charging</option></select>}>
        {list.loading && !list.data ? <Loading /> : <Table rows={asList(list.data)} columns={[
          { label: "Name", render: (r) => <>{r.name || "(unnamed)"} <Sim show={r.is_simulation} /></> }, { label: "Kind", key: "kind" }, { label: "Provenance", key: "provenance" },
          { label: "Availability", render: (r) => <Badge v={r.availability?.status || "unknown"} /> }, { label: "Last verified", render: (r) => fmt.dt(r.availability?.verified_at) },
          { label: "Reliability", render: (r) => (typeof r.reliability === "object" ? r.reliability?.label || JSON.stringify(r.reliability) : r.reliability ?? "—") },
          { label: "Report availability", render: (r) => (
            <span style={{ display: "flex", gap: 4 }}>
              {["available", "limited", "unavailable"].map((s) => <button key={s} className="btn sm" onClick={() => report(r, s, can("facility.manage"))}>{s}</button>)}
            </span>) },
        ]} />}
        <p className="muted small">Reports by facility managers are marked verified; other users' reports are recorded as user-reported only.</p>
      </Card>
      {can("facility.manage") && (
        <Card title="Add a facility (user-reported)">
          <div className="row">
            <Field label="Kind"><select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="fuel">Fuel</option><option value="ev">EV charging</option></select></Field>
            <Field label="Name"><input value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            <Field label="Latitude *"><input type="number" step="any" value={f.lat ?? ""} onChange={(e) => setF({ ...f, lat: Number(e.target.value) })} /></Field>
            <Field label="Longitude *"><input type="number" step="any" value={f.lon ?? ""} onChange={(e) => setF({ ...f, lon: Number(e.target.value) })} /></Field>
          </div>
          <button className="btn primary" disabled={f.lat == null || f.lon == null} onClick={() => run(() => api.post("/facilities", f), "Facility added (availability unknown).")}>Add</button>
        </Card>
      )}
    </Page>
  );
}
