import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, ErrorBox, Notice, Table, Badge, Loading, Sim } from "../components/ui.jsx";

export default function Alerts() {
  const { can } = useAuth();
  const [status, setStatus] = useState("open");
  const [sev, setSev] = useState("");
  const list = useData(() => api.get("/alerts", { status, severity: sev }), [status, sev]);
  const [err, setErr] = useState(null);
  const set = async (a, s) => { setErr(null); try { await api.post(`/alerts/${a.id}/status`, { status: s }); list.reload(); } catch (e) { setErr(e.message); } };
  return (
    <Page title="Emergency Response & Alerts" subtitle="In-app alerts only.">
      <Notice kind="info">{list.data?.channels || "In-app only: no SMS, e-mail or push provider is integrated, so none of those are sent."}</Notice>
      <ErrorBox error={err || list.error} />
      <Card title="Alerts" right={<span style={{ display: "flex", gap: 6 }}>
        <select value={status} onChange={(e) => setStatus(e.target.value)}>{["open", "acknowledged", "resolved", ""].map((s) => <option key={s} value={s}>{s || "all"}</option>)}</select>
        <select value={sev} onChange={(e) => setSev(e.target.value)}>{["", "critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s || "any severity"}</option>)}</select></span>}>
        {list.loading && !list.data ? <Loading /> : <Table rows={asList(list.data)} columns={[
          { label: "Severity", render: (r) => <Badge v={r.severity} /> }, { label: "Alert", render: (r) => <><b>{r.title}</b> <Sim show={r.is_simulation} /><div className="muted small">{r.message}</div></> },
          { label: "Category", key: "category" }, { label: "Source", key: "source" }, { label: "Last seen", render: (r) => <>{fmt.dt(r.last_seen_at)} {r.occurrences > 1 && <span className="muted small">×{r.occurrences}</span>}</> },
          { label: "Status", render: (r) => <Badge v={r.status} /> },
          { label: "", render: (r) => can("alert.manage") && <span style={{ display: "flex", gap: 4 }}>{r.status === "open" && <button className="btn sm" onClick={() => set(r, "acknowledged")}>Acknowledge</button>}{r.status !== "resolved" && <button className="btn sm" onClick={() => set(r, "resolved")}>Resolve</button>}</span> },
        ]} empty="No alerts match." />}
      </Card>
    </Page>
  );
}
