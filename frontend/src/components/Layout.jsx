import { NavLink, Outlet } from "react-router-dom";
import { useEffect, useState } from "react";
import { LogOut, Menu, WifiOff, Wifi, FlaskConical } from "lucide-react";
import { useAuth } from "../lib/auth.jsx";
import { NAV } from "../nav.js";
import { api } from "../lib/api.js";
import { listQueue, syncQueue } from "../lib/offline.js";
import { t } from "../lib/i18n.js";

const ROLE = { admin: "Administrator", operations_manager: "Operations Manager", field_officer: "Field Officer", incident_verifier: "Incident Verifier", logistics_coordinator: "Logistics Coordinator", viewer: "Viewer / Analyst" };

export default function Layout() {
  const { user, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [pending, setPending] = useState(0);
  const [sim, setSim] = useState(false);

  const refreshQ = async () => setPending((await listQueue()).length);
  useEffect(() => {
    const up = async () => { setOnline(true); try { await syncQueue(api); } catch { /* keep drafts */ } refreshQ(); };
    const down = () => setOnline(false);
    window.addEventListener("online", up); window.addEventListener("offline", down);
    window.addEventListener("nerlogix-queue", refreshQ);
    refreshQ();
    if (navigator.onLine) syncQueue(api).then(refreshQ).catch(() => {});
    api.get("/dashboard").then((d) => setSim(!!d.has_simulation_data)).catch(() => {});
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); window.removeEventListener("nerlogix-queue", refreshQ); };
  }, []);

  return (
    <div className="shell">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <div className="brand"><div className="logo">N</div><div><b>{t("app.name")}</b><small>North Eastern Region</small></div></div>
        <nav>
          {NAV.filter((n) => can(n.perm)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} onClick={() => setOpen(false)} className={({ isActive }) => (isActive ? "active" : "")}>
              <n.icon size={17} /> <span>{n.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="side-foot">
          <div className="who"><b>{user.full_name || user.username}</b><small>{ROLE[user.role] || user.role}</small></div>
          <button className="btn ghost" onClick={logout}><LogOut size={15} /> Sign out</button>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="btn icon menu" onClick={() => setOpen(!open)} aria-label="Menu"><Menu size={18} /></button>
          <div className="topbar-title">{t("app.tagline")}</div>
          <div className="topbar-right">
            {sim && <span className="badge sim"><FlaskConical size={11} /> SIMULATION DATA PRESENT</span>}
            {pending > 0 && <span className="badge amber" title="Offline report drafts waiting to sync">{pending} unsynced draft{pending > 1 ? "s" : ""}</span>}
            <span className={`badge ${online ? "green" : "orange"}`}>{online ? <><Wifi size={11} /> Online</> : <><WifiOff size={11} /> Offline</>}</span>
          </div>
        </header>
        <main><Outlet /></main>
        <footer className="foot">{t("disclaimer.decision_support")}</footer>
      </div>
    </div>
  );
}
