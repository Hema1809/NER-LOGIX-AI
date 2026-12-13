import { useEffect, useState } from "react";
import { MapContainer, TileLayer, GeoJSON, CircleMarker, Marker, Popup, Polyline, useMap, useMapEvents } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export const NE_CENTER = [26.2, 93.5];
export const LAYER_STYLE = {
  state_capital: { color: "#1d4ed8", shape: "square", label: "State capital" },
  district_hq: { color: "#0e7490", shape: "circle", label: "District HQ" },
  village: { color: "#15803d", shape: "circle", label: "Village" },
  hospital: { color: "#be123c", shape: "plus", label: "Hospital" },
  fuel: { color: "#b45309", shape: "diamond", label: "Fuel (mapped; availability unknown unless verified)" },
  ev: { color: "#0d9488", shape: "diamond", label: "EV charger (mapped)" },
  weather: { color: "#475569", shape: "circle", label: "Weather point" },
  historical: { color: "#78716c", shape: "triangle", label: "Historical landslide (NASA GLC; reported events)" },
  predicted: { color: "#7c3aed", shape: "triangle", label: "Predicted risk - NOT a verified incident" },
  reported: { color: "#2563eb", shape: "circle", label: "Reported - unverified" },
  verified: { color: "#dc2626", shape: "circle", label: "Verified incident" },
  report: { color: "#0284c7", shape: "circle", label: "Field report" },
  closed_or_rejected: { color: "#9ca3af", shape: "circle", label: "Closed / rejected" },
};
const ROAD_COLOR = { open: "#16a34a", restricted: "#d97706", closed: "#dc2626", unknown: "#6b7280" };
const TERRAIN_COLORS = {
  plain_valley: "#22c55e",
  plateau_valley: "#eab308",
  rolling: "#38bdf8",
  hilly: "#f97316",
  steep_mountain: "#ef4444",
  very_steep_mountain: "#991b1b",
  unknown: "#9ca3af",
};

const icon = (shape, color) => {
  const svg = {
    square: `<rect x="3" y="3" width="14" height="14" fill="${color}" stroke="#fff" stroke-width="2"/>`,
    triangle: `<polygon points="10,2 18,17 2,17" fill="${color}" stroke="#fff" stroke-width="2"/>`,
    diamond: `<polygon points="10,1 19,10 10,19 1,10" fill="${color}" stroke="#fff" stroke-width="2"/>`,
    plus: `<path d="M7 2h6v5h5v6h-5v5H7v-5H2V7h5z" fill="${color}" stroke="#fff" stroke-width="1.5"/>`,
    circle: `<circle cx="10" cy="10" r="7" fill="${color}" stroke="#fff" stroke-width="2"/>`,
  }[shape] || "";
  return L.divIcon({ className: "sym", html: `<svg width="20" height="20" viewBox="0 0 20 20">${svg}</svg>`, iconSize: [20, 20], iconAnchor: [10, 10] });
};

/** Lightweight grid clustering (no plugin dependency): groups points that fall in the same screen cell at the current zoom. */
function Clustered({ features, onPick }) {
  const map = useMap();
  useMapState(); // re-render on zoom so clusters recompute
  const z = map.getZoom();
  const cell = 360 / Math.pow(2, z + 3);
  const buckets = new Map();
  features.forEach((f) => {
    const [lon, lat] = f.geometry.coordinates;
    const key = z >= 11 ? `${f.properties.kind}:${f.properties.id ?? f.geometry.coordinates.join(",")}` : `${Math.floor(lat / cell)}:${Math.floor(lon / cell)}:${f.properties.kind}`;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(f);
  });
  return [...buckets.values()].map((group, i) => {
    const [lon, lat] = group[0].geometry.coordinates;
    const p = group[0].properties;
    if (group.length > 1) {
      return (
        <CircleMarker key={`c${i}`} center={[lat, lon]} radius={12 + Math.min(10, Math.log2(group.length) * 3)} pathOptions={{ color: "#fff", weight: 2, fillColor: (LAYER_STYLE[p.kind] || {}).color || "#444", fillOpacity: 0.85 }}
          eventHandlers={{ click: () => map.setView([lat, lon], Math.min(z + 2, 18)) }}>
          <Popup>{group.length} {p.kind} points. Zoom in to see each one.</Popup>
        </CircleMarker>
      );
    }
    const st = LAYER_STYLE[p.kind] || { color: "#444", shape: "circle" };
    return (
      <Marker key={p.id ?? `m${i}`} position={[lat, lon]} icon={icon(st.shape, st.color)} eventHandlers={onPick ? { click: () => onPick(p) } : {}}>
        <Popup><PopupBody p={p} /></Popup>
      </Marker>
    );
  });
}
function useMapState() {
  const [n, setN] = useState(0);
  useMapEvents({ zoomend: () => setN((x) => x + 1) });
  return [n, setN];
}

const hide = new Set(["kind", "id", "simulation"]);
function PopupBody({ p }) {
  const st = LAYER_STYLE[p.kind];
  return (
    <div className="popup">
      <strong>{p.name || st?.label || p.kind}</strong>
      {p.simulation && <div className="badge sim">SIMULATION DATA</div>}
      <div className="muted small">{st?.label}</div>
      <dl>{Object.entries(p).filter(([k, v]) => !hide.has(k) && v !== null && v !== undefined && v !== "" && k !== "name").slice(0, 10).map(([k, v]) => <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{String(v)}</dd></div>)}</dl>
    </div>
  );
}

function FlyTo({ target }) {
  const map = useMap();
  useEffect(() => { if (target) map.flyTo([target.lat, target.lon], target.zoom || 12); }, [target, map]);
  return null;
}
function Fit({ bounds }) {
  const map = useMap();
  useEffect(() => { if (bounds && bounds.length > 1) map.fitBounds(bounds, { padding: [30, 30] }); }, [bounds, map]);
  return null;
}
function Clicks({ onClick }) { useMapEvents({ click: (e) => onClick && onClick(e.latlng) }); return null; }

/** layers: { name: FeatureCollection }  roads: FeatureCollection with properties.status  routes: [{coords:[[lat,lon]], color}] */
export default function MapView({ layers = {}, roads, routes = [], boundaries, terrain, flyTo, onMapClick, markers = [], height = 560, fitTo }) {
  return (
    <div className="map-shell" style={{ height }}>
      <MapContainer center={NE_CENTER} zoom={7} scrollWheelZoom style={{ height: "100%", width: "100%" }}>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <FlyTo target={flyTo} />
        <Fit bounds={fitTo} />
        <Clicks onClick={onMapClick} />
        {boundaries?.features?.length > 0 && <GeoJSON key={`b${boundaries.features.length}`} data={boundaries} style={{ color: "#334155", weight: 1, fillOpacity: 0.02 }} />}
        {terrain?.features?.length > 0 && terrain.features.map((f, i) => {
  const terrainClass = f.properties?.terrain_class || "unknown";

  return (
    <CircleMarker
      key={`t${i}`}
      center={[
        f.geometry.coordinates[1],
        f.geometry.coordinates[0]
      ]}
      radius={8}
      pathOptions={{
        color: "#ffffff",
        weight: 1.5,
        fillColor: TERRAIN_COLORS[terrainClass] || TERRAIN_COLORS.unknown,
        fillOpacity: 0.9
      }}
    >
      <Popup>
        <PopupBody p={f.properties} />
      </Popup>
    </CircleMarker>
  );
})}
        {roads?.features?.map((f, i) => (
          <GeoJSON key={`r${i}${f.properties.status}`} data={f} style={{ color: ROAD_COLOR[f.properties.status] || ROAD_COLOR.unknown, weight: f.properties.status === "closed" ? 5 : 3, dashArray: f.properties.status === "unknown" ? "4 4" : undefined }}
            onEachFeature={(ft, layer) => layer.bindPopup(`<b>${ft.properties.name || "Road segment"}</b><br/>status: ${ft.properties.status}<br/><span style="font-size:11px">id: ${ft.properties._id || ""}</span>${ft.properties.simulation ? "<br/>SIMULATION" : ""}`)} />
        ))}
        {Object.entries(layers).map(([name, fc]) => name === "roads" || name === "routes" || !fc?.features ? null : (
          <Clustered key={name} features={fc.features.filter((f) => f.geometry?.type === "Point")} />
        ))}
        {routes.map((r, i) => <Polyline key={i} positions={r.coords} pathOptions={{ color: r.color || "#2563eb", weight: r.weight || 5, dashArray: r.dashed ? "8 8" : undefined }}><Popup>{r.label}</Popup></Polyline>)}
        {markers.map((m, i) => <CircleMarker key={i} center={[m.lat, m.lon]} radius={8} pathOptions={{ color: "#fff", weight: 2, fillColor: m.color || "#111827", fillOpacity: 1 }}><Popup>{m.label}</Popup></CircleMarker>)}
      </MapContainer>
    </div>
  );
}

export function Legend({ kinds }) {
  return (
    <div className="legend">
      {kinds.map((k) => LAYER_STYLE[k] && <div key={k} className="legend-row"><span className={`dot ${LAYER_STYLE[k].shape}`} style={{ background: LAYER_STYLE[k].color }} />{LAYER_STYLE[k].label}</div>)}
      <div className="legend-row"><span className="line" style={{ background: ROAD_COLOR.open }} />Road open</div>
      <div className="legend-row"><span className="line" style={{ background: ROAD_COLOR.restricted }} />Restricted</div>
      <div className="legend-row"><span className="line" style={{ background: ROAD_COLOR.closed }} />Closed (verified)</div>
      <div className="legend-row"><span className="line dashed" style={{ background: ROAD_COLOR.unknown }} />Status unknown (not "open")</div>
    </div>
  );
}
