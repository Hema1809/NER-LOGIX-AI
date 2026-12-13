import { useState } from "react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList, fmt } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Badge, Loading } from "../components/ui.jsx";

const ROLES = ["admin", "operations_manager", "field_officer", "incident_verifier", "logistics_coordinator", "viewer"];
export default function Users() {
  const { user, can } = useAuth();
  const users = useData(() => api.get("/users"), []);
  const [tab, setTab] = useState("users");
  const [action, setAction] = useState("");
  const audit = useData(() => (can("audit.view") ? api.get("/audit-logs", { limit: 200, action }) : Promise.resolve({ items: [] })), [action, tab]);
  const [f, setF] = useState({ role: "viewer" });
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const run = async (fn, ok) => { setErr(null); setMsg(null); try { await fn(); setMsg(ok); users.reload(); } catch (e) { setErr(e.message); } };
  return (
    <Page title="User Management & Audit" subtitle="Roles are enforced by the server on every request. Role changes and password resets revoke the user's sessions.">
      <div className="tabs">{[["users", "Users"], ["audit", "Audit log"]].map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      <ErrorBox error={err} />{msg && <Notice kind="ok">{msg}</Notice>}
      {tab === "users" && (
        <>
          <Card title="Create user">
            <div className="row">
              {[["username", "Username *"], ["full_name", "Full name"], ["email", "Email"], ["organisation", "Organisation"]].map(([k, l]) => <Field key={k} label={l}><input value={f[k] || ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>)}
              <Field label="Temporary password * (min 10)"><input type="password" autoComplete="new-password" value={f.password || ""} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
              <Field label="Role"><select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></Field>
            </div>
            <button className="btn primary" disabled={!f.username || (f.password || "").length < 10} onClick={() => run(async () => { await api.post("/users", Object.fromEntries(Object.entries(f).filter(([, v]) => v))); setF({ role: "viewer" }); }, "User created.")}>Create</button>
          </Card>
          <Card title="Users">{users.loading && !users.data ? <Loading /> : <Table rows={asList(users.data)} columns={[
            { label: "Username", render: (r) => <>{r.username} {r.id === user.id && <Badge v="info">you</Badge>}</> }, { label: "Name", render: (r) => r.full_name || "—" },
            { label: "Role", render: (r) => <select value={r.role} disabled={r.id === user.id} onChange={(e) => run(() => api.patch(`/users/${r.id}`, { role: e.target.value }), "Role updated; sessions revoked.")}>{ROLES.map((x) => <option key={x}>{x}</option>)}</select> },
            { label: "Active", render: (r) => <input type="checkbox" checked={r.active} disabled={r.id === user.id} onChange={(e) => run(() => api.patch(`/users/${r.id}`, { active: e.target.checked }), "Status updated.")} /> },
            { label: "Last login", render: (r) => fmt.dt(r.last_login_at) },
            { label: "Reset password", render: (r) => <button className="btn sm" onClick={() => { const p = window.prompt("New password (min 10 characters):"); if (p) run(() => api.patch(`/users/${r.id}`, { new_password: p }), "Password reset; sessions revoked."); }}>Reset</button> },
          ]} />}</Card>
        </>
      )}
      {tab === "audit" && (
        <Card title="Audit log (append-only)" right={<input placeholder="filter by action, e.g. incident.verify" value={action} onChange={(e) => setAction(e.target.value)} style={{ width: 240 }} />}>
          {!can("audit.view") ? <Notice kind="warn">Your role cannot view audit logs.</Notice> : <Table rows={asList(audit.data)} columns={[
            { label: "When", render: (r) => fmt.dt(r.at) }, { label: "User", render: (r) => r.actor_username || "—" }, { label: "Action", key: "action" }, { label: "Entity", render: (r) => `${r.entity_type || ""} ${r.entity_id ? "…" + String(r.entity_id).slice(-6) : ""}` },
            { label: "Detail", render: (r) => <span className="small muted">{r.detail ? JSON.stringify(r.detail).slice(0, 120) : ""}</span> },
          ]} />}
        </Card>
      )}
    </Page>
  );
}
