import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, fmt, asList } from "../lib/useData.js";
import { Page, Card, Loading, ErrorBox, Badge, Table, Notice, Field, Sim } from "../components/ui.jsx";

const NEXT = {
  PREDICTED: ["UNDER_REVIEW", "REJECTED", "ARCHIVED"], REPORTED: ["UNDER_REVIEW", "REJECTED", "DUPLICATE", "UNVERIFIED"], UNDER_REVIEW: ["VERIFIED", "REJECTED", "DUPLICATE", "UNVERIFIED"],
  UNVERIFIED: ["UNDER_REVIEW", "REJECTED", "ARCHIVED"], VERIFIED: ["ACTIVE", "PARTIALLY_OPEN", "CLEARED"], ACTIVE: ["PARTIALLY_OPEN", "CLEARED"], PARTIALLY_OPEN: ["ACTIVE", "CLEARED"],
  CLEARED: ["ARCHIVED", "REOPENED"], REOPENED: ["ACTIVE", "PARTIALLY_OPEN", "CLEARED"], REJECTED: ["UNDER_REVIEW", "ARCHIVED"], DUPLICATE: ["UNDER_REVIEW", "ARCHIVED"], ARCHIVED: [],
};
const FILTERS = ["", "PREDICTED", "REPORTED", "UNDER_REVIEW", "VERIFIED", "ACTIVE", "PARTIALLY_OPEN", "CLEARED", "REJECTED", "DUPLICATE", "UNVERIFIED", "ARCHIVED"];

export default function Incidents() {
  const [status, setStatus] = useState("");
  const list = useData(() => api.get("/incidents", { status }), [status]);
  const [sel, setSel] = useState(null);
  return (
    <Page title="Incidents" subtitle="Lifecycle: predicted / reported → under review → verified → active → cleared → archived. Only verified incidents affect road status.">
      <Card title="Incident register" right={<select value={status} onChange={(e) => setStatus(e.target.value)} style={{ width: 190 }}>{FILTERS.map((s) => <option key={s} value={s}>{s || "All statuses"}</option>)}</select>}>
        <ErrorBox error={list.error} onRetry={list.reload} />
        {list.loading && !list.data ? <Loading /> : <Table rows={asList(list.data)} onRow={setSel} columns={[
          { label: "Updated", render: (r) => fmt.dt(r.updated_at || r.created_at) }, { label: "Type", key: "incident_type" }, { label: "Status", render: (r) => <Badge v={r.status} /> },
          { label: "Severity", render: (r) => <Badge v={r.severity} /> }, { label: "Source", render: (r) => <>{r.source} <Sim show={r.is_simulation} /></> },
          { label: "Roads", render: (r) => (r.road_segment_ids?.length ? `${r.road_segment_ids.length} confirmed` : "none confirmed") },
        ]} />}
      </Card>
      {sel && <Detail id={sel.id} onClose={() => { setSel(null); list.reload(); }} />}
    </Page>
  );
}

function Detail({ id, onClose }) {
  const { user } = useAuth();
  const { data: inc, loading, error, reload } = useData(() => api.get(`/incidents/${id}`), [id]);
  const [to, setTo] = useState("");
  const [remarks, setRemarks] = useState("");
  const [segs, setSegs] = useState("");
  const [blocks, setBlocks] = useState(true);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const act = async (fn, ok) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); setRemarks(""); await reload(); } catch (e) { setErr(e.message); } };
  const i = inc?.incident || inc;
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between" }}><h3>Incident detail</h3><button className="btn sm" onClick={onClose}>Close</button></div>
        {loading && !inc ? <Loading /> : error ? <ErrorBox error={error} /> : (
          <>
            <dl className="kv" style={{ margin: "10px 0" }}>
              <dt>Status</dt><dd><Badge v={i.status} /> <Sim show={i.is_simulation} /></dd><dt>Type</dt><dd>{i.incident_type}</dd><dt>Location</dt><dd>{fmt.num(i.lat, 4)}, {fmt.num(i.lon, 4)}</dd>
              <dt>Source</dt><dd>{i.source}</dd><dt>Description</dt><dd>{i.description || "—"}</dd><dt>Confirmed road segments</dt><dd>{(i.road_segment_ids || []).join(", ") || "none"}</dd>
            </dl>
            {i.status === "PREDICTED" && <Notice kind="warn">This is a PREDICTION, not a verified incident. It cannot close a road.</Notice>}
            <h4>Change status</h4>
            <div className="row">
              <Field label="New status"><select value={to} onChange={(e) => setTo(e.target.value)}><option value="">Select…</option>{(NEXT[i.status] || []).map((s) => <option key={s}>{s}</option>)}</select></Field>
              <Field label="Remarks (required for verify / reject / clear / reopen)"><input value={remarks} onChange={(e) => setRemarks(e.target.value)} /></Field>
            </div>
            <button className="btn primary" disabled={!to} onClick={() => act(() => api.post(`/incidents/${id}/transition`, { to_status: to, remarks }), `Moved to ${to}.`)}>Apply</button>
            <p className="muted small">The server checks your role and separation of duties (you cannot verify an incident that contains your own report).</p>
            <h4>Confirm affected road segments</h4>
            <p className="muted small">A human must confirm which road segments an incident blocks. Nothing is closed automatically. Segment ids can be copied from the Road Network map popups.</p>
            <Field label="Segment ids (comma separated)"><input value={segs} onChange={(e) => setSegs(e.target.value)} /></Field>
            <label className="layer-row"><input type="checkbox" checked={blocks} onChange={(e) => setBlocks(e.target.checked)} /> Incident blocks the road (otherwise only restricts)</label>
            <button className="btn" disabled={!segs.trim()} onClick={() => act(() => api.post(`/incidents/${id}/road-association`, { segment_ids: segs.split(",").map((s) => s.trim()).filter(Boolean), blocks_road: blocks, remarks }), "Road association saved.")}>Confirm association</button>
            <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
            <h4>History</h4>
            <ul className="timeline">{(inc.history || []).map((h, k) => <li key={k}><b>{h.from_status || "new"} → {h.to_status}</b> <span className="muted small">{h.by_username} · {fmt.dt(h.at)}</span>{h.remarks && <div className="small">{h.remarks}</div>}</li>)}</ul>
            {inc.reports?.length > 0 && <><h4>Linked field reports ({inc.reports.length})</h4>{inc.reports.map((r) => <div key={r.id} className="small">• {r.description} {(r.photo_ids || []).length > 0 && <span className="muted">({r.photo_ids.length} photo(s))</span>}</div>)}</>}
          </>
        )}
        <span hidden>{user?.id}</span>
      </div>
    </div>
  );
}
