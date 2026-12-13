import { useEffect, useState } from "react";
import { MapPin, Send, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, fmt, asList } from "../lib/useData.js";
import { newClientId, listQueue, saveDraft, removeDraft, syncQueue } from "../lib/offline.js";
import { Page, Card, Field, useForm, Badge, Table, Notice, ErrorBox, Sim } from "../components/ui.jsx";

const TYPES = ["landslide", "road_blockage", "flooding", "bridge_damage", "road_damage", "other"];
const readFile = (f) => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });

export default function Reports() {
  const { can } = useAuth();
  const f = useForm({ report_type: "landslide", severity: "medium", lat: "", lon: "", description: "", state: "", district: "", road_name: "", road_blocked: false, gps_accuracy_m: "" });
  const [photos, setPhotos] = useState([]);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  const [queue, setQueue] = useState([]);
  const [mine, setMine] = useState(true);
  const list = useData(() => api.get("/reports", { mine }), [mine]);
  const loadQ = async () => setQueue(await listQueue());
  useEffect(() => { loadQ(); }, []);

  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => f.set({ ...f.v, lat: +p.coords.latitude.toFixed(6), lon: +p.coords.longitude.toFixed(6), gps_accuracy_m: Math.round(p.coords.accuracy) }),
    (e) => setErr(`Could not read GPS: ${e.message}. Enter coordinates manually.`), { enableHighAccuracy: true, timeout: 15000 });

  const payload = (client_id) => {
    const v = f.v;
    const body = { client_id, report_type: v.report_type, severity: v.severity, lat: Number(v.lat), lon: Number(v.lon), description: v.description, photos, observed_at: new Date().toISOString() };
    ["state", "district", "road_name"].forEach((k) => { if (v[k]) body[k] = v[k]; });
    if (v.road_blocked) body.road_blocked = true;
    if (v.gps_accuracy_m !== "") body.gps_accuracy_m = Number(v.gps_accuracy_m);
    return body;
  };

  const submit = async (e) => {
    e.preventDefault(); setErr(null); setMsg(null);
    if (f.v.lat === "" || f.v.lon === "") return setErr("Latitude and longitude are required (use the GPS button or type them).");
    const cid = newClientId();
    const body = payload(cid);
    if (!navigator.onLine) { await saveDraft(body); window.dispatchEvent(new Event("nerlogix-queue")); setMsg("You are offline. The report is saved on this device as an UNSYNCED draft and will be sent automatically when you are back online. It has not been received by the server."); f.reset(); setPhotos([]); return loadQ(); }
    try { await api.post("/reports", body); setMsg("Report submitted. It is UNVERIFIED until a verifier reviews it."); f.reset(); setPhotos([]); list.reload(); }
    catch (x) {
      if (x.status === 0) { await saveDraft(body); window.dispatchEvent(new Event("nerlogix-queue")); setMsg("Server unreachable. Saved on this device as an UNSYNCED draft; it will retry automatically."); f.reset(); setPhotos([]); loadQ(); }
      else setErr(x.message);
    }
  };
  const sync = async () => { const r = await syncQueue(api); setMsg(`Sync: ${r.sent} sent, ${r.failed} failed (will retry), ${r.rejected} rejected by the server (edit or discard).`); window.dispatchEvent(new Event("nerlogix-queue")); loadQ(); list.reload(); };
  const discard = async (id) => { await removeDraft(id); window.dispatchEvent(new Event("nerlogix-queue")); loadQ(); };
  const pick = async (e) => { const fs = [...e.target.files].slice(0, 4 - photos.length); setPhotos([...photos, ...(await Promise.all(fs.map(readFile)))]); e.target.value = ""; };

  return (
    <Page title="Field Reports" subtitle="Submit a field observation. Reports are unverified until reviewed by an authorised verifier.">
      <div className="grid g2">
        {can("report.create") && (
          <Card title="New report">
            <form onSubmit={submit}>
              <div className="row">
                <Field label="Type"><select {...f.bind("report_type")}>{TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
                <Field label="Severity (your estimate)"><select {...f.bind("severity")}>{["low", "medium", "high", "critical"].map((t) => <option key={t}>{t}</option>)}</select></Field>
              </div>
              <div className="row">
                <Field label="Latitude"><input type="number" step="any" min="-90" max="90" {...f.bind("lat", "number")} /></Field>
                <Field label="Longitude"><input type="number" step="any" min="-180" max="180" {...f.bind("lon", "number")} /></Field>
                <Field label="GPS accuracy (m)"><input type="number" min="0" {...f.bind("gps_accuracy_m", "number")} /></Field>
              </div>
              <button type="button" className="btn sm" onClick={locate}><MapPin size={13} /> Use my GPS</button>
              <div className="row" style={{ marginTop: 10 }}>
                <Field label="State"><input {...f.bind("state")} /></Field><Field label="District"><input {...f.bind("district")} /></Field><Field label="Road name"><input {...f.bind("road_name")} /></Field>
              </div>
              <label className="layer-row"><input type="checkbox" {...f.bind("road_blocked", "check")} /> Road appears blocked</label>
              <Field label="Description (min 5 characters)"><textarea required minLength={5} maxLength={2000} {...f.bind("description")} /></Field>
              <Field label={`Photos (max 4, JPEG/PNG/WebP) - ${photos.length} attached`} hint="Photos are stored with the report; do not include faces or private information."><input type="file" accept="image/jpeg,image/png,image/webp" multiple onChange={pick} /></Field>
              <ErrorBox error={err} />
              {msg && <Notice kind="ok">{msg}</Notice>}
              <button className="btn primary"><Send size={14} /> Submit report</button>
            </form>
          </Card>
        )}
        <div>
          <Card title={`Offline drafts on this device (${queue.length})`} right={<button className="btn sm" onClick={sync}><RefreshCw size={13} /> Sync now</button>}>
            {queue.length === 0 ? <p className="muted">No unsynced drafts.</p> : queue.map((q) => (
              <div key={q.client_id} style={{ display: "flex", justifyContent: "space-between", gap: 8, padding: "6px 0", borderBottom: "1px solid #eef1f5" }}>
                <div><b>{q.report_type}</b> · {q.severity} <Badge v={q.state === "rejected" ? "high" : "amber"}>{q.state === "rejected" ? "REJECTED - edit/discard" : "UNSYNCED"}</Badge>
                  <div className="muted small">{fmt.dt(q.queued_at)} · attempts {q.attempts} {q.error && `· ${q.error}`}</div></div>
                <button className="btn sm danger" onClick={() => discard(q.client_id)} aria-label="Discard draft"><Trash2 size={13} /></button>
              </div>
            ))}
            <p className="muted small">Drafts retry automatically when the connection returns. Each has a unique id so retries never create duplicates.</p>
          </Card>
        </div>
      </div>
      <Card title="Submitted reports" right={<label className="layer-row"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> only mine</label>}>
        <ErrorBox error={list.error} />
        <Table rows={asList(list.data)} columns={[
          { label: "When", render: (r) => fmt.dt(r.created_at) }, { label: "Type", key: "report_type" }, { label: "Severity", render: (r) => <Badge v={r.severity} /> },
          { label: "Review", render: (r) => <Badge v={r.review_status} /> }, { label: "Location", render: (r) => `${fmt.num(r.lat, 4)}, ${fmt.num(r.lon, 4)}` },
          { label: "Description", render: (r) => <>{r.description} <Sim show={r.is_simulation} /></> },
        ]} />
      </Card>
    </Page>
  );
}
