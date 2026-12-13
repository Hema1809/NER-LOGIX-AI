# The 22-step end-to-end scenario, in the app

Use **Settings & Data → Load SIMULATION demo data** first (everything it creates is badged SIMULATION), or use real data if you ingested it.
Create these accounts in **Users & Audit** (passwords ≥ 10 chars): `fo1` Field Officer, `ver1` Incident Verifier, `log1` Logistics Coordinator, `ops1` Operations Manager. Sign in as the right user for each step (separate browsers/profiles are easiest).
The automated version of this exact flow, at service level, is `backend/tests/test_scenario_e2e.py` (passes). The UI click-through itself has **not** been executed by the author.

| # | Step | Where / who |
|---|---|---|
| 1 | Weather monitoring flags heavy rain | **Weather** (any role; "Refresh now" needs ops/admin). Needs internet. Without it cards say *Unavailable* - the scenario can still continue from step 4. |
| 2 | Risk engine flags a vulnerable location | **AI / ML Risk** → "Location assessments" (rule-based weather × terrain). Ops/verifier: "Scan & create predicted incidents" creates **PREDICTED** incidents + alerts. |
| 3 | ML prediction (only if a real model is registered) | Same table, "ML relative likelihood" column. Otherwise it explains why none exists. |
| 4 | Field officer submits a GPS report | **Field Reports** as `fo1` → Use my GPS (or type coordinates), photo optional, Submit. Try turning off your network: the report is saved as an UNSYNCED draft and sent when you reconnect. |
| 5 | Verifier reviews | **Incidents** as `ver1` → open the incident created from the report → status *UNDER_REVIEW* |
| 6 | Incident verified | *VERIFIED* with remarks (a verifier cannot verify an incident containing their own report) |
| 7 | Road segments identified | In the incident dialog → "Confirm affected road segments": paste segment id(s) from the **Road Network** map popups, tick "blocks the road". Nothing is closed automatically. |
| 8 | Route planning recalculates accessibility | **Road Network** shows the segment *closed*; **Route Planner**: click origin and destination |
| 9 | Alternatives generated | Result table: shortest / fastest / risk-aware + alternatives, with warnings |
| 10 | Village needs assessed | **Villages & Needs** → Needs tab (`log1`) |
| 11 | Villages prioritised | **Villages & Needs** → Priorities (click a row for the score breakdown) |
| 12 | Cargo allocated | **Cargo** (stock) → **Delivery Plans** → Generate plan (`log1`) → allocation, unmet demand table |
| 13 | Vehicles selected | Plan detail → "Vehicles & routes" (capacity, restrictions respected) |
| 14 | Fuel/EV feasibility | "Range check" column (20 % reserve; unverified stations not counted); **Fuel & EV** for facility provenance |
| 15 | Manager approves | `ops1` → Plan detail → Approve (the creator cannot approve their own plan) |
| 16 | Delivery proceeds | `log1` → Dispatch → "Record delivery" per stop |
| 17 | New disruption | `ver1` verifies another incident and confirms its road segment (as steps 4-7) on a segment used by the plan |
| 18 | Affected deliveries identified | **Delivery Plans** banner "plan(s) need review"; **Alerts** shows a replanning alert; plan status *REPLAN_REQUIRED / STOPPED_FOR_REVIEW* |
| 19 | Dynamic replanning | `ops1`/`log1` → Plan detail → Replan → version 2 (stock conserved, delivered quantities deducted) → Approve |
| 20 | Delivery resumes | Dispatch v2 → Record remaining deliveries |
| 21 | Incident cleared | **Incidents** → *CLEARED* (with remarks) - the road returns from *closed* |
| 22 | Histories recorded | Plan detail "Version history & approvals"; Incident dialog "History"; **Users & Audit → Audit log**; **Analytics** (replanning history, delivery performance; CSV/PDF export) |
