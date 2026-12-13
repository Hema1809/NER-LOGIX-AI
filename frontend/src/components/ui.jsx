import { AlertTriangle, Loader2, Inbox, FlaskConical } from "lucide-react";
import { useState } from "react";

export const Page = ({ title, subtitle, actions, children }) => (
  <div className="page">
    <div className="page-head">
      <div><h1>{title}</h1>{subtitle && <p className="muted">{subtitle}</p>}</div>
      <div className="actions">{actions}</div>
    </div>
    {children}
  </div>
);

export const Card = ({ title, right, children, className = "" }) => (
  <section className={`card ${className}`}>
    {(title || right) && <header className="card-head"><h3>{title}</h3><div>{right}</div></header>}
    <div className="card-body">{children}</div>
  </section>
);

export const Loading = ({ text = "Loading…" }) => <div className="state"><Loader2 className="spin" size={18} /> {text}</div>;
export const Empty = ({ text = "Nothing to show yet.", hint }) => <div className="state"><Inbox size={18} /> <div>{text}{hint && <div className="muted small">{hint}</div>}</div></div>;
export const ErrorBox = ({ error, onRetry }) => error ? (
  <div className="alert-box err" role="alert"><AlertTriangle size={16} /> <span>{error}</span>{onRetry && <button className="btn sm" onClick={onRetry}>Retry</button>}</div>
) : null;

export const Notice = ({ kind = "info", children }) => <div className={`alert-box ${kind}`}>{children}</div>;
export const Sim = ({ show = true }) => show ? <span className="badge sim" title="Simulation / demo record - not real data"><FlaskConical size={11} /> SIMULATION</span> : null;

const TONES = {
  critical: "red", high: "orange", severe: "red", medium: "amber", moderate: "amber", low: "green", info: "blue", unknown: "grey",
  fresh: "green", stale: "amber", unavailable: "grey", open: "green", closed: "red", restricted: "amber",
  VERIFIED: "green", ACTIVE: "red", PREDICTED: "purple", REPORTED: "blue", UNDER_REVIEW: "amber", REJECTED: "grey", DUPLICATE: "grey", UNVERIFIED: "amber",
  CLEARED: "green", PARTIALLY_OPEN: "amber", REOPENED: "orange", ARCHIVED: "grey",
  PENDING_APPROVAL: "amber", APPROVED: "blue", IN_PROGRESS: "purple", COMPLETED: "green", CLOSED: "grey", REPLAN_REQUIRED: "orange", STOPPED_FOR_REVIEW: "red", SUPERSEDED: "grey", CANCELLED: "grey",
  available: "green", unavailable_: "grey", limited: "amber", acknowledged: "blue", resolved: "green",
};
export const Badge = ({ v, children }) => <span className={`badge ${TONES[v] || "grey"}`}>{children ?? String(v ?? "—").replaceAll("_", " ")}</span>;

export function Table({ columns, rows, empty = "No records.", onRow, rowKey = (r, i) => r.id ?? r._id ?? i }) {
  if (!rows || rows.length === 0) return <Empty text={empty} />;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{columns.map((c) => <th key={c.key || c.label}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey(r, i)} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? "clickable" : ""}>
              {columns.map((c) => <td key={c.key || c.label}>{c.render ? c.render(r) : (r[c.key] ?? "—")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const Field = ({ label, children, hint }) => <label className="field"><span>{label}</span>{children}{hint && <small className="muted">{hint}</small>}</label>;

/** Small controlled form helper: const f = useForm({a:1}); <input {...f.bind("a")} /> */
export function useForm(initial) {
  const [v, setV] = useState(initial);
  return {
    v, set: setV, reset: () => setV(initial),
    bind: (k, type) => ({
      value: v[k] ?? "",
      onChange: (e) => setV({ ...v, [k]: type === "number" ? (e.target.value === "" ? "" : Number(e.target.value)) : type === "check" ? e.target.checked : e.target.value }),
      ...(type === "check" ? { checked: !!v[k], value: undefined } : {}),
    }),
  };
}

export const Stat = ({ label, value, sub, tone }) => (
  <div className={`stat ${tone || ""}`}><div className="stat-v">{value}</div><div className="stat-l">{label}</div>{sub && <div className="stat-s">{sub}</div>}</div>
);

export const Disclaimer = ({ text }) => <p className="disclaimer">{text || "Decision-support prototype. Predictions are not verified incidents, and no road or route is certified safe. Verify with local authorities before acting."}</p>;
