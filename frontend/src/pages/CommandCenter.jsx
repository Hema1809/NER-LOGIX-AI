import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { api } from "../lib/api.js";
import { useData, fmt } from "../lib/useData.js";
import { Page, Card, Stat, Loading, ErrorBox, Badge, Empty, Notice, Sim } from "../components/ui.jsx";
import { BarBox, PieBox, toRows } from "../components/Charts.jsx";

export default function CommandCenter() {
  const { data: d, loading, error, reload } = useData(() => api.get("/dashboard"), []);
  if (loading && !d) return <Loading />;
  if (error && !d) return <Page title="Command Center"><ErrorBox error={error} onRetry={reload} /></Page>;
  const k = d.kpis, w = k.weather_status || {};
  const roadColors = { open: "#16a34a", restricted: "#d97706", closed: "#dc2626", unknown: "#9ca3af" };
  return (
    <Page title="Command Center" subtitle="Operational picture across the eight NE states" actions={<button className="btn" onClick={reload}><RefreshCw size={14} /> Refresh</button>}>
      {d.has_simulation_data && <Notice kind="warn">Simulation / demo records are present ({Object.entries(d.simulation_records).filter(([, n]) => n).map(([c, n]) => `${n} ${c}`).join(", ")}). They are labelled <Sim /> and are not real data. Administrators can remove them in Settings.</Notice>}
      <div className="grid g4" style={{ marginBottom: 14 }}>
        <Stat label="Active verified incidents" value={k.active_incidents} tone="red" />
        <Stat label="Unverified reports" value={k.unverified_reports} tone="amber" sub="not confirmed" />
        <Stat label="At-risk road segments" value={k.at_risk_road_segments} sub={`of ${k.road_segments_total} mapped`} tone="amber" />
        <Stat label="Critical village needs" value={k.critical_village_needs} tone="red" />
        <Stat label="Pending deliveries" value={k.pending_deliveries} tone="purple" />
        <Stat label="Completed deliveries" value={k.completed_deliveries} />
        <Stat label="Vehicles available" value={`${k.vehicles_available}/${k.vehicles_total}`} />
        <Stat label="Open alerts" value={k.open_alerts} tone="amber" />
        <Stat label="Weather: fresh / stale / unavailable" value={`${w.fresh ?? 0} / ${w.stale ?? 0} / ${w.unavailable ?? 0}`} tone={w.unavailable ? "grey" : undefined} sub="unavailable ≠ no rain" />
      </div>
      <div className="grid g2">
        <Card title="Incidents by status"><BarBox data={toRows(d.charts.incidents_by_status)} bars={[{ key: "value", name: "Incidents" }]} /></Card>
        <Card title="Road status (unknown is not open)"><PieBox data={toRows(d.charts.road_status).map((r) => ({ ...r, color: roadColors[r.name] }))} /></Card>
        <Card title="Rainfall, past vs next 24 h (mm)" right={<span className="muted small">Open-Meteo; gaps mean no data</span>}>
          <BarBox data={d.charts.rainfall_24h.filter((r) => r.status !== "unavailable")} bars={[{ key: "past", name: "Past 24 h" }, { key: "next", name: "Next 24 h" }]} />
          {d.charts.rainfall_24h.some((r) => r.status === "unavailable") && <p className="muted small">{d.charts.rainfall_24h.filter((r) => r.status === "unavailable").length} location(s) have no weather data and are omitted (not shown as 0 mm).</p>}
        </Card>
        <Card title="Delivery plans by status"><BarBox data={toRows(d.charts.plans_by_status)} bars={[{ key: "value", name: "Plans" }]} /></Card>
        <Card title="Open alerts" right={<Link to="/alerts">All alerts</Link>}>
          {d.alerts.length === 0 ? <Empty text="No open alerts." /> : d.alerts.map((a) => (
            <div key={a.id} style={{ padding: "6px 0", borderBottom: "1px solid #eef1f5" }}><Badge v={a.severity} /> <b>{a.title}</b> <Sim show={a.is_simulation} /><div className="muted small">{a.message}</div></div>
          ))}
        </Card>
        <Card title="Top village priorities" right={<Link to="/villages">Details</Link>}>
          {d.top_villages.length === 0 ? <Empty text="No open village needs." /> : d.top_villages.map((v) => (
            <div key={v.village_id} style={{ padding: "6px 0" }}><b>{v.village_name || v.village_id}</b> <Badge v={v.level} /> <span className="muted small">score {fmt.num(v.score)}</span>
              <div className="pri-bar"><div style={{ width: `${Math.min(100, v.score)}%` }} /></div></div>
          ))}
        </Card>
        <Card title="Recent activity">
          {d.recent_activity.length === 0 ? <Empty text="No activity yet." /> : <ul className="timeline">{d.recent_activity.map((a, i) => <li key={i}><b>{a.text}</b> <span className="muted small">{a.by || "system"} · {fmt.dt(a.at)}</span></li>)}</ul>}
        </Card>
      </div>
    </Page>
  );
}
