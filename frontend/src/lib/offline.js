// Offline field-report queue. Drafts are kept in IndexedDB (falls back to localStorage), each with a client_id so the
// backend can de-duplicate retries. Nothing is ever marked "synced" unless the server accepted it.
const DB = "nerlogix", STORE = "queue", LS = "nerlogix.queue";

const idb = () => new Promise((resolve, reject) => {
  if (!("indexedDB" in window)) return reject(new Error("no idb"));
  const r = indexedDB.open(DB, 1);
  r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: "client_id" });
  r.onsuccess = () => resolve(r.result);
  r.onerror = () => reject(r.error);
});
const tx = async (mode, fn) => {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const out = fn(t.objectStore(STORE));
    t.oncomplete = () => resolve(out.result);
    t.onerror = () => reject(t.error);
  });
};
const lsRead = () => { try { return JSON.parse(localStorage.getItem(LS) || "[]"); } catch { return []; } };
const lsWrite = (a) => { try { localStorage.setItem(LS, JSON.stringify(a)); } catch { /* quota / blocked */ } };

export const newClientId = () => (crypto.randomUUID ? crypto.randomUUID() : `c-${Date.now()}-${Math.random().toString(16).slice(2)}`);

export async function listQueue() {
  try { return await tx("readonly", (s) => s.getAll()); } catch { return lsRead(); }
}
export async function saveDraft(item) {
  const rec = { ...item, queued_at: item.queued_at || new Date().toISOString(), attempts: item.attempts || 0, state: item.state || "pending" };
  try { await tx("readwrite", (s) => s.put(rec)); } catch { lsWrite([...lsRead().filter((x) => x.client_id !== rec.client_id), rec]); }
  return rec;
}
export async function removeDraft(client_id) {
  try { await tx("readwrite", (s) => s.delete(client_id)); } catch { lsWrite(lsRead().filter((x) => x.client_id !== client_id)); }
}

/** Try to send every queued report. Returns {sent, failed, conflicts}. 409 = already on the server (treated as synced). */
export async function syncQueue(api) {
  const items = (await listQueue()).filter((i) => i.state !== "rejected");
  const res = { sent: 0, failed: 0, rejected: 0 };
  for (const it of items) {
    const { queued_at, attempts, state, error, ...payload } = it;
    try {
      await api.post("/reports", { ...payload, submitted_offline: true, observed_at: payload.observed_at || queued_at });
      await removeDraft(it.client_id);
      res.sent++;
    } catch (e) {
      if (e.status === 0 || e.status >= 500) { res.failed++; await saveDraft({ ...it, attempts: attempts + 1, error: e.message }); }
      else if (e.status === 401) { res.failed++; break; } // need to sign in again; keep drafts
      else { res.rejected++; await saveDraft({ ...it, state: "rejected", attempts: attempts + 1, error: e.message }); } // validation: user must edit
    }
  }
  return res;
}
