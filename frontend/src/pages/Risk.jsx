import { useState } from "react";
import { ScanSearch } from "lucide-react";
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
  Table,
  Disclaimer
} from "../components/ui.jsx";
import { BarBox } from "../components/Charts.jsx";

export default function RiskPage() {
  const { can } = useAuth();

  const ov = useData(() => api.get("/risk/overview"), []);
  const model = useData(() => api.get("/risk/model"), []);

  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);

  const scan = async () => {
    setBusy(true);

    try {
      const r = await api.post("/risk/scan");

      setMsg(
        `Scan complete: ${r.predicted_incidents_created} new PREDICTED incident(s). Predictions are not verified incidents.`
      );

      await ov.reload();
    } catch (e) {
      setMsg(e.message);
    }

    setBusy(false);
  };

  const m = model.data;
  const modelAvailable = m?.available === true;

  return (
    <Page
      title="AI / ML Risk"
      subtitle="Independent rule-based weather and terrain assessments, alongside ML predictions when a valid trained model is available. Missing inputs are unknown, never safe."
      actions={
        can("incident.manage") && (
          <button
            className="btn primary"
            disabled={busy}
            onClick={scan}
          >
            <ScanSearch size={14} />
            {busy ? "Scanning..." : "Scan & create predicted incidents"}
          </button>
        )
      }
    >
      {msg && <Notice kind="info">{msg}</Notice>}

      <ErrorBox error={ov.error} onRetry={ov.reload} />

      {/* MODEL STATUS */}
      <Card title="Model status">
        {model.loading ? (
          <Loading />
        ) : !modelAvailable ? (
          <Notice kind="warn">
            <b>ML model: Not trained / unavailable.</b>
            <br />
            {m?.reason || "No trained model registered."}
            <br />
            <br />
            The platform currently uses rule-based weather and terrain
            assessments only. No ML predictions or accuracy metrics
            are available.
          </Notice>
        ) : (
          <>
            <Notice kind="success">
              A trained ML model is registered and available.
            </Notice>

            <dl className="kv">
              <dt>Model</dt>
              <dd>
                {m.model_id} ({m.algorithm})
              </dd>

              <dt>Metrics (held-out test set)</dt>
              <dd>
                {Object.entries(m.metrics || {})
                  .filter(([, v]) => typeof v === "number")
                  .map(([k, v]) => `${k}: ${v.toFixed(3)}`)
                  .join(" · ") || "Not available"}
              </dd>

              <dt>Data provenance</dt>
              <dd>
                {typeof m.provenance === "string"
                  ? m.provenance
                  : JSON.stringify(m.provenance)}
              </dd>
            </dl>

            {(m.caveats || []).map((c, i) => (
              <div key={i} className="muted small">
                • {c}
              </div>
            ))}

            {m.feature_importance && (
              <BarBox
                data={Object.entries(m.feature_importance).map(
                  ([name, v]) => ({
                    name,
                    v: Number(v)
                  })
                )}
                bars={[{ key: "v", name: "Importance" }]}
                height={220}
              />
            )}
          </>
        )}
      </Card>

      {/* LOCATION ASSESSMENTS */}
      <Card title="Location assessments">
        {ov.loading ? (
          <Loading />
        ) : (
          <Table
            rows={ov.data || []}
            rowKey={(r) => r.location_id}
            columns={[
              {
                label: "Location",
                render: (r) => (
                  <>
                    <b>{r.name}</b>
                    <div className="muted small">{r.state}</div>
                  </>
                )
              },
              {
                label: "Weather data",
                render: (r) => (
                  <Badge v={r.weather_status || "unknown"} />
                )
              },
              {
                label: "Rule-based weather",
                render: (r) => (
                  <>
                    <Badge v={r.rule_based?.weather?.level || "unknown"} />
                    <div className="muted small">
                      {r.rule_based?.weather?.reasons?.[0] ||
                        "Weather assessment unavailable"}
                    </div>
                  </>
                )
              },
              {
                label: "Terrain vulnerability",
                render: (r) => (
                  <>
                    <Badge
                      v={r.rule_based?.terrain?.level || "unknown"}
                    />
                    <div className="muted small">
                      {r.rule_based?.terrain?.basis ||
                        "Terrain information unavailable"}
                    </div>
                  </>
                )
              },
              {
                label: "ML relative likelihood",
                render: (r) =>
                  r.ml?.available ? (
                    <>
                      <b>
                        {fmt.num(r.ml.probability * 100, 0)}%
                      </b>

                      {r.ml.flag && (
                        <Badge v="high">Flagged</Badge>
                      )}

                      {!r.ml.flag && (
                        <Badge v="low">Not flagged</Badge>
                      )}
                    </>
                  ) : (
                    <>
                      <Badge v="unknown">
                        Unavailable
                      </Badge>

                      <div className="muted small">
                        Reason:{" "}
                        {r.ml?.reason ||
                          "Required input features are missing or unreliable."}
                      </div>
                    </>
                  )
              }
            ]}
          />
        )}
      </Card>

      {/* DISCLAIMER */}
      <Disclaimer
        text={
          modelAvailable
            ? "ML output represents relative likelihood of a REPORTED event, learned from historical landslide records and sampled pseudo-absences. The dataset is incomplete and reporting-biased. The output is not a calibrated real-world probability, verified incident, or safety clearance."
            : "No trained ML model is currently registered. Only rule-based weather and terrain assessments are displayed. These assessments are screening aids, not verified incidents, geotechnical assessments, or safety clearances."
        }
      />
    </Page>
  );
}