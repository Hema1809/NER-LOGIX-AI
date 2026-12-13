import { api } from "../lib/api.js";
import { useData } from "../lib/useData.js";
import { Page, Card, Loading, ErrorBox, Notice, Stat } from "../components/ui.jsx";
import { PieBox, toRows } from "../components/Charts.jsx";
import MapView from "../components/MapView.jsx";

export default function Terrain() {
  const sum = useData(() => api.get("/terrain/summary"), []);
  const geo = useData(() => api.get("/terrain/geojson", { limit: 3000 }), []);
  if (sum.loading && !sum.data) return <Loading />;
  const s = sum.data || {};
  return (
    <Page title="Terrain" subtitle="Elevation and slope samples (Open-Meteo elevation grid and/or user-processed DEM). Slope is derived, with its own uncertainty.">
      <ErrorBox error={sum.error || geo.error} />
      {!s.samples ? <Notice kind="warn">No terrain samples loaded. Run <code>python scripts/ingest_terrain_openmeteo.py</code> (needs internet) or <code>scripts/process_dem.py</code> with your own DEM. Nothing is invented.</Notice> : (
        <div className="grid g3" style={{ marginBottom: 14 }}>
          <Stat label="Terrain samples" value={s.samples} />
          <Stat label="Share of samples with slope ≥ 25°" value={s.steep_share == null ? "—" : `${(s.steep_share * 100).toFixed(0)}%`} tone="amber" />
          <Card title="Terrain classes"><PieBox data={toRows(s.classes)} height={180} /></Card>
        </div>
      )}
      <Card title="Terrain samples (coloured by class)"><MapView terrain={geo.data} height={480} /></Card>
      <Notice kind="info">{s.gsi || "Geological Survey of India landslide susceptibility data is not bundled: some GSI products are restricted. If you hold a licence, load your own file with scripts/ingest_gsi.py."}</Notice>
      <p className="disclaimer">Terrain class is a screening aid only. It is not a geotechnical assessment and not a slope-stability certificate.</p>
    </Page>
  );
}
