import { useState } from "react";
import { Download, FileText } from "lucide-react";
import { api } from "../lib/api.js";
import { useData } from "../lib/useData.js";
import { Page, Card, ErrorBox, Notice, Loading, Table } from "../components/ui.jsx";
import { BarBox } from "../components/Charts.jsx";

const TITLES = { incident_history: "Incident history", district_risk: "District-wise risk", weather_trends: "Weather trends", village_priority: "Village prioritisation", cargo_distribution: "Cargo distribution",
  vehicle_utilisation: "Vehicle utilisation", delivery_performance: "Delivery performance", road_accessibility: "Road accessibility", replanning_history: "Replanning history", model_evaluation: "ML model evaluation" };

export default function Analytics() {
  const names = useData(() => api.get("/analytics"), []);
  const [name, setName] = useState("incident_history");
  const rep = useData(() => api.get(`/analytics/${name}`), [name]);
  const [err, setErr] = useState(null);
  const dl = async (ext) => { setErr(null); try { await api.download(`/analytics/${name}/${ext}`, `${name}.${ext}`); } catch (e) { setErr(e.message); } };
  const r = rep.data;
  return (
    <Page title="Analytics & Reports" subtitle="Every report is generated from current application data. Empty data gives empty reports - nothing is simulated." actions={<>
      <button className="btn" onClick={() => dl("csv")}><Download size={14} /> CSV</button><button className="btn" onClick={() => dl("pdf")}><FileText size={14} /> PDF</button></>}>
      <div className="tabs">{(names.data?.reports || Object.keys(TITLES)).map((n) => <button key={n} className={n === name ? "on" : ""} onClick={() => setName(n)}>{TITLES[n] || n}</button>)}</div>
      <ErrorBox error={err || rep.error} onRetry={rep.reload} />
      {rep.loading && !r ? <Loading /> : r && (
        <>
          {r.note && <Notice kind="info">{r.note}</Notice>}
          {r.chart?.labels?.length > 0 && <Card title={r.title}><BarBox data={r.chart.labels.map((l, i) => ({ name: String(l), v: r.chart.values[i] }))} bars={[{ key: "v", name: r.title }]} /></Card>}
          <Card title={`${r.title} (${r.row_count} rows)`} right={<span className="muted small">generated {new Date(r.generated_at).toLocaleString()}</span>}>
            <Table rows={r.rows.map((row, i) => ({ id: i, row }))} columns={r.columns.map((c, i) => ({ label: c, render: (x) => (x.row[i] === null || x.row[i] === undefined ? "—" : String(x.row[i])) }))} empty="No data for this report yet." />
          </Card>
        </>
      )}
    </Page>
  );
}
