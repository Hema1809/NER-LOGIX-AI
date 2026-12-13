import { useState } from "react";
import { CloudRain, RefreshCw } from "lucide-react";
import { api } from "../lib/api.js";
import { useAuth } from "../lib/auth.jsx";
import { useData, fmt } from "../lib/useData.js";
import {
Page,
Card,
Loading,
ErrorBox,
Badge,
Notice,
Empty
} from "../components/ui.jsx";
import { BarBox } from "../components/Charts.jsx";

export default function Weather() {
const { can } = useAuth();

const { data, loading, error, reload } = useData(
() => api.get("/weather"),
[]
);

const [busy, setBusy] = useState(false);
const [sel, setSel] = useState(null);
const [hist, setHist] = useState(null);
const [msg, setMsg] = useState(null);

// Refresh weather data
const refresh = async () => {
setBusy(true);
setMsg(null);


try {
  const r = await api.post("/weather/refresh?force=true");
  setMsg(`Refresh finished: ${JSON.stringify(r)}`);
  await reload();
} catch (e) {
  setMsg(e.message);
}

setBusy(false);


};

// Load 30-day historical weather data
const open = async (r) => {
setSel(r);
setHist("loading");


try {
  const response = await api.get(
    `/weather/${r.location_id}/history`,
    { days: 30 }
  );

  setHist(response);
} catch (e) {
  setHist({ error: e.message });
}


};

if (loading && !data) {
return <Loading />;
}

const items = data?.items || [];

// Extract historical rainfall records from the API response
const historySeries = Array.isArray(hist?.series)
? hist.series
: [];

return (
<Page
title="Weather"
subtitle="Open-Meteo forecast + observations for each state capital seed point. Unavailable or stale data is never shown as zero or as 'fresh'."
actions={
can("weather.refresh") && (
<button          className="btn primary"          onClick={refresh}          disabled={busy}        >
\<RefreshCw
size={14}
className={busy ? "spin" : ""}
/>
Refresh now
\</button>
)
}
>
\<ErrorBox error={error} onRetry={reload} />


  {msg && <Notice kind="info">{msg}</Notice>}

  {items.length === 0 ? (
    <Empty text="No weather locations." />
  ) : (
    <div className="grid g3">
      {items.map((r) => (
        <Card
          key={r.location_id}
          title={
            <>
              {r.name}{" "}
              <span className="muted small">
                {r.state}
              </span>
            </>
          }
          right={<Badge v={r.status} />}
        >
          {r.status === "unavailable" ? (
            <p className="muted">
              No weather data available yet. This is{" "}
              <b>not</b> a "no rain" reading. {r.note}
            </p>
          ) : (
            <dl className="kv">
              <dt>Temperature</dt>
              <dd>{fmt.num(r.temperature_c)} °C</dd>

              <dt>Humidity</dt>
              <dd>{fmt.num(r.humidity_pct, 0)} %</dd>

              <dt>Wind</dt>
              <dd>{fmt.num(r.wind_kmh)} km/h</dd>

              <dt>Rain past 24 h</dt>
              <dd>{fmt.num(r.rain_past_24h_mm)} mm</dd>

              <dt>Rain next 24 h</dt>
              <dd>{fmt.num(r.rain_next_24h_mm)} mm</dd>

              <dt>Last success</dt>
              <dd>{fmt.dt(r.last_success_at)}</dd>
            </dl>
          )}

          {r.status === "stale" && (
            <Notice kind="warn">
              Stale: showing the last good values; the latest
              fetch failed or is old.
            </Notice>
          )}

          <div style={{ marginTop: 8 }}>
            Rule-based risk:{" "}
            <Badge v={r.risk?.level} />
          </div>

          {r.risk?.reasons?.slice(0, 2).map((x, i) => (
            <div key={i} className="muted small">
              • {x}
            </div>
          ))}

          <button
            className="btn sm"
            style={{ marginTop: 8 }}
            onClick={() => open(r)}
          >
            <CloudRain size={13} />
            30-day history
          </button>
        </Card>
      ))}
    </div>
  )}

  {/* Historical rainfall chart */}
  {sel && (
    <Card
      title={`Observed rainfall - ${sel.name} (last 30 days)`}
      right={
        <button
          className="btn sm"
          onClick={() => {
            setSel(null);
            setHist(null);
          }}
        >
          Close
        </button>
      }
    >
      {hist === "loading" ? (
        <Loading />
      ) : hist?.error ? (
        <ErrorBox error={hist.error} />
      ) : hist?.available === false ? (
        <Notice kind="warn">
          {hist.reason || "History unavailable."}
        </Notice>
      ) : historySeries.length === 0 ? (
        <Empty text="No historical rainfall records available." />
      ) : (
        <>
          <BarBox
            data={historySeries.map((d) => ({
              name: (d.date || "").slice(5),
              mm: d.precip_mm ?? null
            }))}
            bars={[
              {
                key: "mm",
                name: "Rain (mm)"
              }
            ]}
          />

          <p className="muted small" style={{ marginTop: 10 }}>
            Source: {hist.source || "Open-Meteo historical archive"}.
            Showing {hist.available_days ?? historySeries.length}{" "}
            available daily records.
          </p>
        </>
      )}
    </Card>
  )}

  <p className="disclaimer">
    Data: Open-Meteo (non-commercial use; check their terms before
    any commercial deployment). Weather risk bands are IMD-style
    rule thresholds, not an IMD warning.
  </p>
</Page>


);
}
