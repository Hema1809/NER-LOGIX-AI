import { useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, asList } from "../lib/useData.js";
import { Page, Card, Field, ErrorBox, Notice, Table, Loading } from "./ui.jsx";

/** Generic list + create/edit page. fields: [{k,label,type:'text'|'number'|'select'|'check'|'datetime',options,required,hint}] */
export default function Crud({ title, subtitle, endpoint, perm, columns, fields, extra, children, transform }) {
  const { can } = useAuth();
  const list = useData(() => api.get(endpoint), [endpoint]);
  const [edit, setEdit] = useState(null); // null | {} (new) | record
  const [v, setV] = useState({});
  const [err, setErr] = useState(null);
  const [msg, setMsg] = useState(null);
  const open = (rec) => { setEdit(rec); setV(rec && rec.id ? { ...rec } : { ...(rec || {}) }); setErr(null); setMsg(null); };
  const save = async (e) => {
    e.preventDefault(); setErr(null);
    const body = {};
    fields.forEach((f) => {
      const val = v[f.k];
      if (val === undefined || val === "" || val === null) return;
      body[f.k] = f.type === "number" ? Number(val) : f.type === "datetime" ? new Date(val).toISOString() : val;
    });
    try {
      if (edit?.id) await api.patch(`${endpoint}/${edit.id}`, transform ? transform(body) : body); else await api.post(endpoint, transform ? transform(body) : body);
      setMsg("Saved."); setEdit(null); list.reload();
    } catch (x) { setErr(x.message); }
  };
  const items = asList(list.data);
  return (
    <Page title={title} subtitle={subtitle} actions={can(perm) && <button className="btn primary" onClick={() => open({})}><Plus size={14} /> Add</button>}>
      <ErrorBox error={list.error} onRetry={list.reload} />
      {msg && <Notice kind="ok">{msg}</Notice>}
      {extra && extra(list.data)}
      {edit && can(perm) && (
        <Card title={edit.id ? "Edit" : "Add"} right={<button className="btn sm" onClick={() => setEdit(null)}>Cancel</button>}>
          <form onSubmit={save}>
            <div className="row">
              {fields.map((f) => (
                <Field key={f.k} label={f.label + (f.required ? " *" : "")} hint={f.hint}>
                  {f.type === "select" ? <select value={v[f.k] ?? ""} onChange={(e) => setV({ ...v, [f.k]: e.target.value })}><option value="">—</option>{(f.options || []).map((o) => <option key={o} value={o}>{o}</option>)}</select>
                    : f.type === "check" ? <input type="checkbox" checked={!!v[f.k]} onChange={(e) => setV({ ...v, [f.k]: e.target.checked })} />
                    : <input type={f.type === "number" ? "number" : f.type === "datetime" ? "datetime-local" : "text"} step="any" required={f.required && !edit.id} value={v[f.k] ?? ""} onChange={(e) => setV({ ...v, [f.k]: e.target.value })} />}
                </Field>
              ))}
            </div>
            <ErrorBox error={err} />
            <button className="btn primary">Save</button>
          </form>
        </Card>
      )}
      <Card title={`${title} (${items.length})`}>
        {list.loading && !list.data ? <Loading /> : <Table rows={items} columns={columns} onRow={can(perm) ? open : undefined} />}
      </Card>
      {children}
    </Page>
  );
}
