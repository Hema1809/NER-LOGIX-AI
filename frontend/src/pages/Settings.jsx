import { Fragment, useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Loading, Badge } from "../components/ui.jsx";
import { LANGS } from "../lib/i18n.js";

export default function SettingsPage() {
  const { can, user } = useAuth();
  const s = useData(() => api.get("/settings"), []);
  const ds = useData(() => api.get("/data-sources"), []);
  const ready = useData(() => api.get("/health/ready"), []);
  const [pw, setPw] = useState({ old_password: "", new_password: "" });
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const run = async (fn, ok) => { setErr(null); setMsg(null); try { const r = await fn(); setMsg(typeof ok === "function" ? ok(r) : ok); ready.reload(); } catch (e) { setErr(e.message); } };
  const admin = can("settings.manage");
  return (
    <Page title="Settings & Data Sources" subtitle={`Signed in as ${user.username}`}>
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
      <div className="grid g2">
        <Card title="System status">
          {ready.loading ? <Loading /> : ready.data ? <dl className="kv"><dt>API</dt><dd><Badge v={ready.data.status === "ready" ? "available" : "stale"}>{ready.data.status}</Badge></dd>
            <dt>Database</dt><dd>{ready.data.database?.ok ? "connected" : "NOT connected"} {ready.data.database?.backend && `(${ready.data.database.backend})`}</dd>
            <dt>JWT secret</dt><dd>{ready.data.jwt_configured ? "configured" : "NOT configured"}</dd></dl> : <ErrorBox error={ready.error} />}
          <dl className="kv" style={{ marginTop: 8 }}><dt>Language</dt><dd>{Object.values(LANGS).join(", ")} <span className="muted small">(other languages need qualified translators before use)</span></dd></dl>
          {s.data?.runtime && <dl className="kv" style={{ marginTop: 8 }}>{Object.entries(s.data.runtime).map(([k, v]) => <Fragment key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{String(v)}</dd></Fragment>)}</dl>}
        </Card>
        <Card title="Change my password">
          <Field label="Current password"><input type="password" autoComplete="current-password" value={pw.old_password} onChange={(e) => setPw({ ...pw, old_password: e.target.value })} /></Field>
          <Field label="New password (min 10)"><input type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <button className="btn primary" disabled={pw.new_password.length < 10 || !pw.old_password} onClick={() => run(() => api.post("/auth/change-password", pw), "Password changed. All sessions were revoked - sign in again.")}>Change password</button>
        </Card>
      </div>
      {admin && (
        <Card title="Administration">
          <div className="actions">
            <button className="btn" onClick={() => run(() => api.post("/admin/init-db"), "Database collections, validators and indexes ensured.")}>Initialise database / indexes</button>
            <button className="btn" onClick={() => run(() => api.post("/admin/demo/load"), (r) => `Simulation dataset loaded: ${JSON.stringify(r).slice(0, 220)}`)}>Load SIMULATION demo data</button>
            <button className="btn danger" onClick={() => window.confirm("Remove all records flagged as simulation?") && run(() => api.post("/admin/demo/clear"), (r) => `Simulation records removed: ${JSON.stringify(r)}`)}>Remove simulation data</button>
          </div>
          <p className="muted small">The demo dataset is a small synthetic grid with DEMO- names, every record flagged <code>is_simulation</code>. It exists only to demonstrate the workflow and is never real operational data.</p>
        </Card>
      )}
      <Card title="Data sources & provenance">
        {ds.loading ? <Loading /> : <Table rows={asList(ds.data?.static)} rowKey={(r, i) => i} columns={[
          { label: "Source", key: "name" }, { label: "Used for", render: (r) => r.used_for || r.purpose || "—" }, { label: "Licence / access", render: (r) => r.licence || r.license || r.access || "—" }, { label: "Limitations", render: (r) => <span className="small">{r.limitations || r.note || "—"}</span> },
        ]} />}
        {asList(ds.data?.registry).length > 0 && <><h4>Ingestion records</h4><Table rows={asList(ds.data.registry)} columns={[{ label: "Source", render: (r) => r.source || r.name }, { label: "Retrieved", render: (r) => fmt.dt(r.retrieved_at) }, { label: "Records", render: (r) => r.records ?? "—" }, { label: "Notes", render: (r) => r.note || "—" }]} /></>}
      </Card>
      <p className="disclaimer">Map data © OpenStreetMap contributors (ODbL). Weather: Open-Meteo. Landslide events: NASA Global Landslide Catalog. Boundaries: geoBoundaries (CC BY 4.0). Not an official or government system.</p>
    </Page>
  );
}
