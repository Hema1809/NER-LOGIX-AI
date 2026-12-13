import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./lib/auth.jsx";
import Layout from "./components/Layout.jsx";
import AuthPage from "./pages/Auth.jsx";
import { Loading, Notice } from "./components/ui.jsx";
import { NAV } from "./nav.js";
import CommandCenter from "./pages/CommandCenter.jsx";
import LiveMap from "./pages/LiveMap.jsx";
import Weather from "./pages/Weather.jsx";
import Terrain from "./pages/Terrain.jsx";
import RiskPage from "./pages/Risk.jsx";
import Reports from "./pages/Reports.jsx";
import Incidents from "./pages/Incidents.jsx";
import Roads from "./pages/Roads.jsx";
import Routing from "./pages/Routing.jsx";
import Villages from "./pages/Villages.jsx";
import Cargo from "./pages/Cargo.jsx";
import Vehicles from "./pages/Vehicles.jsx";
import FuelEv from "./pages/FuelEv.jsx";
import Multimodal from "./pages/Multimodal.jsx";
import Plans from "./pages/Plans.jsx";
import Alerts from "./pages/Alerts.jsx";
import Analytics from "./pages/Analytics.jsx";
import Users from "./pages/Users.jsx";
import SettingsPage from "./pages/Settings.jsx";

const ELEMENTS = {
  "/": <CommandCenter />, "/map": <LiveMap />, "/weather": <Weather />, "/terrain": <Terrain />, "/risk": <RiskPage />, "/reports": <Reports />,
  "/incidents": <Incidents />, "/roads": <Roads />, "/routing": <Routing />, "/villages": <Villages />, "/cargo": <Cargo />, "/vehicles": <Vehicles />,
  "/fuel": <FuelEv />, "/multimodal": <Multimodal />, "/plans": <Plans />, "/alerts": <Alerts />, "/analytics": <Analytics />, "/users": <Users />, "/settings": <SettingsPage />,
};

function Guard({ perm, children }) {
  const { can } = useAuth();
  return can(perm) ? children : <div className="page"><Notice kind="warn">Your role does not have access to this module. (The server enforces this too.)</Notice></div>;
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <Loading text="Starting…" />;
  if (!user) return <AuthPage />;
  return (
    <Routes>
      <Route element={<Layout />}>
        {NAV.map((n) => <Route key={n.to} path={n.to} element={<Guard perm={n.perm}>{ELEMENTS[n.to]}</Guard>} />)}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
