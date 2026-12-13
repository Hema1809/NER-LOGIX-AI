import { LayoutDashboard, Map, CloudRain, Mountain, BrainCircuit, ClipboardPlus, Siren, Route, Navigation, Home, Package, Truck, Fuel, Plane, ListChecks, Bell, BarChart3, Users, Settings } from "lucide-react";

// 19 sidebar items. `perm` hides an item from roles that lack the permission (the backend enforces it again on every call).
export const NAV = [
  { to: "/", label: "Command Center", icon: LayoutDashboard, perm: "view", end: true },
  { to: "/map", label: "GIS Live Map", icon: Map, perm: "view" },
  { to: "/weather", label: "Weather", icon: CloudRain, perm: "view" },
  { to: "/terrain", label: "Terrain", icon: Mountain, perm: "view" },
  { to: "/risk", label: "AI / ML Risk", icon: BrainCircuit, perm: "view" },
  { to: "/reports", label: "Field Reports", icon: ClipboardPlus, perm: "report.create" },
  { to: "/incidents", label: "Incidents", icon: Siren, perm: "view" },
  { to: "/roads", label: "Road Network", icon: Route, perm: "view" },
  { to: "/routing", label: "Route Planner", icon: Navigation, perm: "route.plan" },
  { to: "/villages", label: "Villages & Needs", icon: Home, perm: "view" },
  { to: "/cargo", label: "Cargo", icon: Package, perm: "view" },
  { to: "/vehicles", label: "Vehicles", icon: Truck, perm: "view" },
  { to: "/fuel", label: "Fuel & EV", icon: Fuel, perm: "view" },
  { to: "/multimodal", label: "Multimodal", icon: Plane, perm: "route.plan" },
  { to: "/plans", label: "Delivery Plans", icon: ListChecks, perm: "view" },
  { to: "/alerts", label: "Alerts", icon: Bell, perm: "view" },
  { to: "/analytics", label: "Analytics & Export", icon: BarChart3, perm: "export" },
  { to: "/users", label: "Users & Audit", icon: Users, perm: "user.manage" },
  { to: "/settings", label: "Settings & Data", icon: Settings, perm: "view" },
];
