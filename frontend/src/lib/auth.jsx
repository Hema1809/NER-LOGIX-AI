import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, tokenStore, setUnauthorizedHandler } from "./api.js";

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [setup, setSetup] = useState(null); // {needs_setup, setup_token_configured}
  const [backendError, setBackendError] = useState(null);

  const logoutLocal = useCallback(() => { tokenStore.clear(); setUser(null); }, []);
  useEffect(() => { setUnauthorizedHandler(logoutLocal); }, [logoutLocal]);

  useEffect(() => {
    (async () => {
      try {
        setSetup(await api.get("/auth/setup-status"));
        if (tokenStore.get()) {
          try { setUser(await api.get("/auth/me")); } catch { tokenStore.clear(); }
        }
      } catch (e) { setBackendError(e.message); }
      setLoading(false);
    })();
  }, []);

  const login = async (username, password) => {
    const r = await api.post("/auth/login", { username, password });
    tokenStore.set(r.access_token);
    setUser(r.user);
  };
  const initialSetup = async (setup_token, username, password, full_name) => {
    await api.post("/auth/setup", { setup_token, username, password, full_name });
    setSetup({ needs_setup: false });
    await login(username, password);
  };
  const logout = async () => { try { await api.post("/auth/logout"); } catch { /* token may already be invalid */ } logoutLocal(); };
  const can = useCallback((perm) => !!user && (user.permissions || []).includes(perm), [user]);

  const value = useMemo(() => ({ user, loading, setup, backendError, login, logout, initialSetup, can }), [user, loading, setup, backendError, can]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
