import { useState } from "react";
import { useAuth } from "../lib/auth.jsx";
import { Card, ErrorBox, Field, Notice, Loading } from "../components/ui.jsx";
import { t } from "../lib/i18n.js";

export default function AuthPage() {
  const { setup, login, initialSetup, backendError, loading } = useAuth();
  const [f, setF] = useState({ username: "", password: "", full_name: "", setup_token: "" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  if (loading) return <Loading />;
  const first = setup?.needs_setup;
  const submit = async (e) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { first ? await initialSetup(f.setup_token, f.username, f.password, f.full_name) : await login(f.username, f.password); }
    catch (x) { setErr(x.message); }
    setBusy(false);
  };
  const on = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) });
  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <div className="logo big">N</div>
        <h1>{t("app.name")}</h1>
        <p className="muted">{t("app.tagline")}</p>
        {backendError && <ErrorBox error={backendError} />}
        {first ? (
          <>
            <Notice>First-time setup: create the administrator account. You need the <code>SETUP_TOKEN</code> from the backend <code>.env</code> file.</Notice>
            {setup && !setup.setup_token_configured && <ErrorBox error="SETUP_TOKEN is not configured on the server. Run scripts/generate_env.py and restart the backend." />}
            <Field label="Setup token"><input type="password" required autoComplete="off" {...on("setup_token")} /></Field>
            <Field label="Full name"><input {...on("full_name")} /></Field>
          </>
        ) : null}
        <Field label="Username"><input required autoComplete="username" {...on("username")} /></Field>
        <Field label="Password" hint={first ? "At least 10 characters." : undefined}><input type="password" required minLength={first ? 10 : 1} autoComplete={first ? "new-password" : "current-password"} {...on("password")} /></Field>
        <ErrorBox error={err} />
        <button className="btn primary wide" disabled={busy || !!backendError}>{busy ? "Please wait…" : first ? "Create administrator" : "Sign in"}</button>
        <p className="disclaimer">Decision-support prototype. No default accounts exist; accounts are created by an administrator.</p>
      </form>
    </div>
  );
}
