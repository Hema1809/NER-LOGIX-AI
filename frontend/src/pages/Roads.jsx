import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData } from "../lib/useData.js";
import { Page, Card, Loading, ErrorBox, Notice, Stat, Field, Table, Badge } from "../components/ui.jsx";
import MapView, { Legend } from "../components/MapView.jsx";

export default function Roads() {
  const { can } = useAuth();
  const stats = useData(() => api.get("/roads/stats"), []);
  const [limit, setLimit] = useState(3000);
  const geo = useData(() => api.get("/roads/geojson", { limit }), [limit]);
  const [seg, setSeg] = useState({ id: "", status: "closed", reason: "" });
  const [bbox, setBbox] = useState({ south: "", west: "", north: "", east: "" });
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const run = async (fn, ok) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); stats.reload(); geo.reload(); } catch (e) { setErr(e.message); } };
  const s = stats.data?.stats, c = stats.data?.connectivity;
  const rows = (geo.data?.features || []).filter((f) => f.properties.status !== "open" && f.properties.status !== "unknown").map((f) => f.properties);
  return (
    <Page title="Road Network" subtitle="Segments from OpenStreetMap (ODbL). 'Unknown' means no verified information - it is not 'open'.">
      <ErrorBox error={stats.error || geo.error} />
      {s && (s.total === 0 ? <Notice kind="warn">No road segments loaded. Use "Import from OSM" below (needs internet + the Overpass API), or load the labelled demo dataset in Settings.</Notice> : (
        <div className="grid g4" style={{ marginBottom: 14 }}>
          <Stat label="Segments" value={s.total} /><Stat label="Open (verified)" value={s.open} /><Stat label="Restricted" value={s.restricted} tone="amber" /><Stat label="Closed" value={s.closed} tone="red" />
          <Stat label="Unknown status" value={s.unknown} tone="grey" />
          {c && <Stat label="Disconnected areas after closures" value={c.fragmentation_caused_by_closures} sub={`${c.components_after_closures} components`} tone="amber" />}
        </div>
      ))}
      <Card title="Map" right={<select value={limit} onChange={(e) => setLimit(+e.target.value)} style={{ width: 130 }}>{[1000, 3000, 8000, 15000].map((n) => <option key={n} value={n}>{n} segments</option>)}</select>}>
        {geo.loading && !geo.data ? <Loading /> : <MapView roads={geo.data} height={520} />}
        <Legend kinds={[]} />
      </Card>
      {rows.length > 0 && <Card title="Closed / restricted segments"><Table rows={rows} rowKey={(r) => r._id} columns={[{ label: "Id", key: "_id" }, { label: "Name", render: (r) => r.name || "—" }, { label: "Status", render: (r) => <Badge v={r.status} /> }, { label: "Reason", render: (r) => r.status_reason || "—" }]} /></Card>}
      {can("road.manage") && (
        <div className="grid g2">
          <Card title="Manual segment status (audited)">
            <div className="row"><Field label="Segment id"><input value={seg.id} onChange={(e) => setSeg({ ...seg, id: e.target.value })} /></Field>
              <Field label="Status"><select value={seg.status} onChange={(e) => setSeg({ ...seg, status: e.target.value })}>{["open", "closed", "restricted", "unknown"].map((x) => <option key={x}>{x}</option>)}</select></Field></div>
            <Field label="Reason (required)"><input value={seg.reason} onChange={(e) => setSeg({ ...seg, reason: e.target.value })} /></Field>
            <button className="btn primary" disabled={!seg.id || seg.reason.length < 3} onClick={() => run(() => api.post(`/roads/${seg.id}/status`, { status: seg.status, reason: seg.reason }), "Road status updated.")}>Apply</button>
          </Card>
          <Card title="Import from OpenStreetMap">
            <p className="muted small">Fetches drivable roads for a small bounding box via the Overpass API. Keep it small (a district, not a state). Requires internet; ODbL attribution applies.</p>
            <div className="row">{["south", "west", "north", "east"].map((k) => <Field key={k} label={k}><input type="number" step="any" value={bbox[k]} onChange={(e) => setBbox({ ...bbox, [k]: e.target.value })} /></Field>)}</div>
            <button className="btn" disabled={Object.values(bbox).some((v) => v === "")} onClick={() => run(async () => { const r = await api.post("/roads/import-osm", Object.fromEntries(Object.entries(bbox).map(([k, v]) => [k, Number(v)]))); setMsg(`Imported: ${JSON.stringify(r)}`); }, null)}>Import</button>
          </Card>
        </div>
      )}
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
    </Page>
  );
}
