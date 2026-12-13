import { useCallback, useEffect, useRef, useState } from "react";

/** Fetch helper with loading / error state and manual reload. `fn` must return a promise. */
export function useData(fn, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try { const d = await fnRef.current(); if (alive.current) setData(d); }
    catch (e) { if (alive.current) setError(e.message || String(e)); }
    finally { if (alive.current) setLoading(false); }
  }, []);
  useEffect(() => { alive.current = true; load(); return () => { alive.current = false; }; }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, loading, reload: load, setData };
}

export const fmt = {
  num: (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d })),
  dt: (v) => { if (!v) return "—"; const d = new Date(v); return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleString(); },
  pct: (v) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(0)}%`),
};

/** The API returns either a bare array or {items:[...]}. */
export const asList = (d) => (Array.isArray(d) ? d : d?.items ?? []);
