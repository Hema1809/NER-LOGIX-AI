import { useState } from "react";
import { api } from "../lib/api.js";
import { useData, asList } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Badge, Disclaimer, Table } from "../components/ui.jsx";
import MapView from "../components/MapView.jsx";

const COL = { risk_aware: "#2563eb", shortest: "#6b7280", fastest: "#7c3aed" };
const ll = (c) => [c[0], c[1]];

export default function Routing() {
  const vehicles = useData(() => api.get("/vehicles"), []);
  const roads = useData(() => api.get("/roads/geojson", { limit: 5000 }), []);

  const [o, setO] = useState(null);
  const [d, setD] = useState(null);
  const [pick, setPick] = useState("origin");

  const [originLat, setOriginLat] = useState("");
  const [originLon, setOriginLon] = useState("");
  const [destLat, setDestLat] = useState("");
  const [destLon, setDestLon] = useState("");

  const [vehicle, setVehicle] = useState("");
  const [algo, setAlgo] = useState("dijkstra");
  const [avoid, setAvoid] = useState(false);
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  const setPoint = (type, lat, lon) => {
    const point = { lat: Number(lat), lng: Number(lon) };

    if (!Number.isFinite(point.lat) || !Number.isFinite(point.lng) ||
        point.lat < -90 || point.lat > 90 ||
        point.lng < -180 || point.lng > 180) {
      setErr("Enter valid latitude and longitude values.");
      return;
    }

    if (type === "origin") {
      setO(point);
      setOriginLat(String(lat));
      setOriginLon(String(lon));
    } else {
      setD(point);
      setDestLat(String(lat));
      setDestLon(String(lon));
    }

    setErr(null);
    setRes(null);
  };

  const click = (p) => {
    if (pick === "origin") {
      setPoint("origin", p.lat, p.lng);
      setPick("destination");
    } else {
      setPoint("destination", p.lat, p.lng);
    }
  };

  const go = async () => {
    if (!o || !d) {
      setErr("Please set both origin and destination.");
      return;
    }

    setBusy(true);
    setErr(null);
    setRes(null);

    try {
      const result = await api.post("/routes/plan", {
        origin_lat: o.lat,
        origin_lon: o.lng,
        dest_lat: d.lat,
        dest_lon: d.lng,
        vehicle_id: vehicle || null,
        algorithm: algo,
        alternatives: 3,
        avoid_unknown: avoid
      });

      setRes(result);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const lines = [];

  if (res?.found) {
    Object.entries(res.routes || {}).forEach(([k, r]) => {
      if (r?.found) {
        lines.push({
          coords: r.coordinates.map(ll),
          color: COL[k],
          weight: k === "risk_aware" ? 6 : 3,
          label: `${k.replace("_", " ")}: ${r.distance_km} km, ${r.time_h} h`,
          dashed: k !== "risk_aware"
        });
      }
    });

    (res.alternatives || []).forEach((r) => {
      if (r?.found) {
        lines.push({
          coords: r.coordinates.map(ll),
          color: "#f59e0b",
          weight: 3,
          dashed: true,
          label: `${r.label}: ${r.distance_km} km`
        });
      }
    });
  }

  const rows = res?.found
    ? [
        ...Object.entries(res.routes || {}).map(([k, r]) => ({
          name: k.replace("_", " "),
          ...r
        })),
        ...(res.alternatives || []).map((r) => ({
          name: r.label,
          ...r
        }))
      ].filter((r) => r.found)
    : [];

  return (
    <Page
      title="Risk-aware Route Planner"
      subtitle="Enter coordinates manually or click the map to select origin and destination. Compares shortest, fastest and risk-weighted routes using Dijkstra or A*."
    >
      <div className="map-layout">
        <div>
          <Card title="Route Inputs">

            <h4>Origin coordinates</h4>

            <div className="grid-2">
              <Field label="Origin latitude">
                <input
                  type="number"
                  step="any"
                  placeholder="Example: 27.1024553"
                  value={originLat}
                  onChange={(e) => setOriginLat(e.target.value)}
                />
              </Field>

              <Field label="Origin longitude">
                <input
                  type="number"
                  step="any"
                  placeholder="Example: 93.6281473"
                  value={originLon}
                  onChange={(e) => setOriginLon(e.target.value)}
                />
              </Field>
            </div>

            <button
              className="btn sm"
              onClick={() => setPoint("origin", originLat, originLon)}
            >
              Set Origin
            </button>

            <hr />

            <h4>Destination coordinates</h4>

            <div className="grid-2">
              <Field label="Destination latitude">
                <input
                  type="number"
                  step="any"
                  placeholder="Example: 27.10059"
                  value={destLat}
                  onChange={(e) => setDestLat(e.target.value)}
                />
              </Field>

              <Field label="Destination longitude">
                <input
                  type="number"
                  step="any"
                  placeholder="Example: 93.6326523"
                  value={destLon}
                  onChange={(e) => setDestLon(e.target.value)}
                />
              </Field>
            </div>

            <button
              className="btn sm"
              onClick={() => setPoint("destination", destLat, destLon)}
            >
              Set Destination
            </button>

            <hr />

            <p className="small">
              You can also select points directly on the map.
              Next map click sets: <b>{pick}</b>
              <button
                className="btn sm"
                onClick={() =>
                  setPick(pick === "origin" ? "destination" : "origin")
                }
              >
                Switch
              </button>
            </p>

            <div className="small">
              <b>Origin:</b> {o ? `${o.lat.toFixed(6)}, ${o.lng.toFixed(6)}` : "Not set"}
              <br />
              <b>Destination:</b> {d ? `${d.lat.toFixed(6)}, ${d.lng.toFixed(6)}` : "Not set"}
            </div>

            <Field label="Vehicle (applies weight / height restrictions)">
              <select
                value={vehicle}
                onChange={(e) => setVehicle(e.target.value)}
              >
                <option value="">No vehicle constraints</option>
                {asList(vehicles.data).map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.vehicle_code} ({v.vehicle_type})
                  </option>
                ))}
              </select>
            </Field>

            <Field label="Algorithm">
              <select value={algo} onChange={(e) => setAlgo(e.target.value)}>
                <option value="dijkstra">Dijkstra</option>
                <option value="astar">A*</option>
              </select>
            </Field>

            <label className="layer-row">
              <input
                type="checkbox"
                checked={avoid}
                onChange={(e) => setAvoid(e.target.checked)}
              />
              Avoid roads with unknown status
            </label>

            <button
              className="btn primary wide"
              disabled={!o || !d || busy}
              onClick={go}
            >
              {busy ? "Computing..." : "Plan Routes"}
            </button>
          </Card>
        </div>

        <div>
          {asList(roads.data?.features).length === 0 && !roads.loading && (
            <Notice kind="warn">
              No road network is loaded. Import OSM roads or load the demo dataset.
            </Notice>
          )}

          <MapView
            roads={roads.data}
            routes={lines}
            markers={[
              o && {
                ...o,
                lon: o.lng,
                color: "#16a34a",
                label: "Origin"
              },
              d && {
                ...d,
                lon: d.lng,
                color: "#dc2626",
                label: "Destination"
              }
            ].filter(Boolean)}
            onMapClick={click}
            height={480}
          />
        </div>
      </div>

      <ErrorBox error={err} />

      {res && !res.found && (
        <Notice kind="warn">
          {res.reason || "No passable route found given verified closures and vehicle restrictions."}
        </Notice>
      )}

      {res?.found && (
        <>
          <Card title="Route Results">
            {(res.explanation || []).map((x, i) => (
              <p key={i} style={{ margin: "4px 0" }}>{x}</p>
            ))}

            <Table
              rows={rows}
              rowKey={(r) => r.name}
              columns={[
                { label: "Route", key: "name" },
                { label: "Distance (km)", render: (r) => r.distance_km },
                { label: "Hours", render: (r) => r.time_h },
                {
                  label: "Risk",
                  render: (r) => (
                    <>
                      <Badge
                        v={
                          r.risk_level === "high"
                            ? "high"
                            : r.risk_level === "moderate"
                            ? "moderate"
                            : "low"
                        }
                      >
                        {r.risk_level}
                      </Badge>
                      <span className="muted small">{r.mean_risk}</span>
                    </>
                  )
                },
                { label: "Unknown-status segments", render: (r) => r.unknown_segments },
                { label: "Restricted segments", render: (r) => r.restricted_segments }
              ]}
            />

            {(res.routes?.risk_aware?.warnings || []).map((w, i) => (
              <Notice key={i} kind="warn">{w}</Notice>
            ))}
          </Card>

          <Disclaimer text={res.disclaimer} />
        </>
      )}
    </Page>
  );
}