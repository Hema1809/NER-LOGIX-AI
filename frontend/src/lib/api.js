// Centralised API client. The JWT lives in sessionStorage (cleared when the tab closes); every call goes through here.
const BASE = (import.meta.env.VITE_API_BASE || "") + "/api";
const KEY = "nerlogix.token";

export const tokenStore = {
  get: () => { try { return sessionStorage.getItem(KEY); } catch { return null; } },
  set: (t) => { try { sessionStorage.setItem(KEY, t); } catch { /* storage blocked */ } },
  clear: () => { try { sessionStorage.removeItem(KEY); } catch { /* ignore */ } },
};

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export class ApiError extends Error {
  constructor(message, status, payload) { super(message); this.status = status; this.payload = payload; }
}

function messageFrom(payload, status) {
  if (!payload) return `Request failed (${status})`;
  if (typeof payload.detail === "string") return payload.detail;
  if (Array.isArray(payload.detail)) return payload.detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
  return payload.error?.message || payload.message || `Request failed (${status})`;
}

async function request(method, path, { body, params, raw } = {}) {
  const url = new URL(BASE + path, window.location.origin);
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v); });
  const headers = {};
  const t = tokenStore.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch (e) {
    throw new ApiError("Cannot reach the server. Check that the backend is running (http://localhost:8000/docs).", 0, null);
  }
  if (raw && res.ok) return res;
  let payload = null;
  try { payload = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    if (res.status === 401 && t) onUnauthorized();
    throw new ApiError(messageFrom(payload, res.status), res.status, payload);
  }
  return payload;
}

export const api = {
  get: (p, params) => request("GET", p, { params }),
  post: (p, body) => request("POST", p, { body: body ?? {} }),
  patch: (p, body) => request("PATCH", p, { body }),
  put: (p, body) => request("PUT", p, { body }),
  // Downloads (CSV / PDF) need the Authorization header, so they are fetched and saved as a Blob.
  download: async (p, filename) => {
    const res = await request("GET", p, { raw: true });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
};
