import { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { api } from "../lib/api.js";
import { Page, Card, ErrorBox, Notice } from "../components/ui.jsx";
import MapView, { Legend } from "../components/MapView.jsx";

const STATES = ["", "Assam", "Arunachal Pradesh", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Sikkim", "Tripura"];
const LABEL = { capitals: "State capitals", district_hq: "District HQs", villages: "Villages", hospitals: "Hospitals", fuel: "Fuel stations (mapped)", ev: "EV chargers (mapped)", weather: "Weather points",
  historical: "Historical landslides", predicted: "Predicted risk", reported: "Reported (unverified)", verified: "Verified incidents", reports: "Field reports", roads: "Road network", routes: "Active delivery routes", vehicles: "Vehicles (live tracking)", terrain: "Terrain samples" };
const KINDS = { capitals: "state_capital", district_hq: "district_hq", villages: "village", hospitals: "hospital", fuel: "fuel", ev: "ev", weather: "weather", historical: "historical", predicted: "predicted", reported: "reported", verified: "verified", reports: "report" };

export default function LiveMap() {
  const [available, setAvailable] = useState([]);
  const [on, setOn] = useState({ capitals: true, verified: true, reported: true, predicted: true, weather: true, roads: true });
  const [state, setState] = useState("");
  const [data, setData] = useState({});
  const [notes, setNotes] = useState({});
  const [showBounds, setShowBounds] = useState(false);
  const [bData, setBData] = useState(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState([]);
  const [fly, setFly] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => { api.get("/map/layers").then((r) => setAvailable(r.layers)).catch((e) => setErr(e.message)); }, []);
  useEffect(() => {
    let alive = true;
    (async () => {
      for (const name of Object.keys(on).filter((n) => on[n])) {
        try {
          const r = await api.get(`/map/layer/${name}`, { state });
          if (!alive) return;
          setData((d) => ({ ...d, [name]: r }));
          setNotes((n) => ({ ...n, [name]: r.note || r.reason || null }));
        } catch (e) { if (alive) setNotes((n) => ({ ...n, [name]: e.message })); }
      }
    })();
    return () => { alive = false; };
  }, [on, state]);
  useEffect(() => { if (showBounds && !bData) api.get("/map/boundaries/district").then(setBData).catch((e) => setErr(e.message)); }, [showBounds, bData]);

  const search = async (e) => { e.preventDefault(); try { setHits(await api.get("/map/search", { q })); } catch (x) { setErr(x.message); } };
  const active = Object.keys(on).filter((n) => on[n] && data[n]);
  const layers = useMemo(() => Object.fromEntries(active.filter((n) => n !== "terrain").map((n) => [n, data[n]])), [data, on]); // eslint-disable-line

  return (
    <Page title="GIS Live Map" subtitle="Toggle layers; each symbol type is distinct. Predictions, reports and verified incidents are never mixed.">
      <ErrorBox error={err} />
      <div className="map-layout">
        <div className="map-side">
          <Card title="Search">
            <form onSubmit={search} style={{ display: "flex", gap: 6 }}><input placeholder="Place, village, district…" value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn icon"><Search size={15} /></button></form>
            {hits.map((h, i) => <div key={i}><button className="btn sm" style={{ margin: "4px 0" }} onClick={() => setFly({ lat: h.lat, lon: h.lon, zoom: 11 })}>{h.name} <span className="muted">({h.type})</span></button></div>)}
          </Card>
          <Card title="Filter">
            <select value={state} onChange={(e) => setState(e.target.value)}>{STATES.map((s) => <option key={s} value={s}>{s || "All states"}</option>)}</select>
          </Card>
          <Card title="Layers">
            {available.map((n) => (
              <label key={n} className="layer-row"><input type="checkbox" checked={!!on[n]} onChange={(e) => setOn({ ...on, [n]: e.target.checked })} />{LABEL[n] || n}</label>
            ))}
            <label className="layer-row"><input type="checkbox" checked={showBounds} onChange={(e) => setShowBounds(e.target.checked)} />District boundaries</label>
          </Card>
          <Card title="Legend"><Legend kinds={[...new Set(active.map((n) => KINDS[n]).filter(Boolean))]} /></Card>
        </div>
        <div>
          {Object.entries(notes).filter(([n, v]) => v && on[n]).map(([n, v]) => <Notice key={n} kind="warn"><b>{LABEL[n] || n}:</b>&nbsp;{v}</Notice>)}
          {on.vehicles && <Notice kind="info">No live vehicle-tracking source is integrated, so vehicle positions are not shown (last-known base positions are in the Vehicles module).</Notice>}
          <MapView layers={layers} roads={on.roads ? data.roads : null} routes={routesFrom(data.routes)} boundaries={showBounds ? bData : null} terrain={on.terrain ? data.terrain : null} flyTo={fly} />
        </div>
      </div>
    </Page>
  );
}

function routesFrom(fc) {
  return (fc?.features || []).filter((f) => f.geometry?.type === "LineString").map((f) => ({ coords: f.geometry.coordinates.map(([lon, lat]) => [lat, lon]), label: f.properties?.label || "Planned route (not certified safe)", dashed: f.properties?.status !== "IN_PROGRESS" }));
}
