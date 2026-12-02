# SafeTwin Safety Platform

**New computer? Follow [FRIEND_SETUP.md](FRIEND_SETUP.md)** for first-time Docker or local setup, model training, credentials, and dashboard Start/Reset instructions.

Single-page operations monitor with black raw-log terminal, machine telemetry,
worker badges, one maintenance multi-agent system and a separate proactive alert monitor, supervisor approvals and a Gantt chart.

- [Frontend](frontend/): React 19, Vite, Tailwind.
- [Backend and test/run commands](backend/README.md): FastAPI, PostgreSQL, LSTM/ONNX,
  LangGraph, Groq and OR-Tools.
- [Example factory policies](backend/policies.yaml): must be replaced for real use.

## Local run

Preserve the existing `.env` files; do not overwrite configured credentials.
From `backend/` (Python 3.11+):

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[test,pipeline]'
# First run only: train synthetic-normal models. Factory deployment needs real normal data.
.\.venv\Scripts\python.exe -m safetwin.models --demo-normal --epochs 8
.\.venv\Scripts\python.exe -m safetwin.serve
```

Use **Start demo** in the dashboard to send fake data; no simulator terminal is required. **Reset demo** clears demo history and stops the stream.

In another terminal, from `frontend/`:

```powershell
corepack pnpm@10.34.3 install --frozen-lockfile
corepack pnpm@10.34.3 run dev
```

Open http://localhost:8443 and API docs at http://localhost:8000/docs.
The dashboard demo sends one raw log per second and telemetry at 1 Hz. After historical normal warmup, at second 10 MOTOR_001 drifts and MOTOR_002 starts a sub-threshold drift (the proactive monitor raises an early warning), and at second 30 MOTOR_002 crosses a safety limit. Every WARN/ERROR/CRITICAL log or safety rule opens an incident: the last logs of that machine are filtered to the relevant ones, then Analyzer (root cause) → Remediation → Policy + digital twin → Planner run, and an incident report sorted by criticality (Critical, High, Normal, Low) is produced. The early warning is linked to the incident with its lead time. The optional standalone simulator has a separate longer scenario.

## Using the page

Filter the terminal by source, severity or log type. Expand a row for original
JSON. Worker badges show presence, zone, motion and battery. The remediation
agent divides missions into mini-tasks with skills, durations, work areas and
dependencies. OR-Tools assigns qualified, available technicians and enforces
mission deadlines. Safe independent work areas may run in parallel after isolation.

Click **Approve plan** before work becomes scheduled. For finished, approved
mini-tasks, click **Mark complete**. Dependencies must be complete first.
Completed tasks leave the Gantt immediately after refresh and remain in the
**Completed tasks** history. The incident resolves once all its tasks are complete.

## Verification

```powershell
# From backend/
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m safetwin.verify
.\.venv\Scripts\python.exe -m safetwin.verify --live-groq
# From frontend/
node --test tests/*.test.mjs
corepack pnpm@10.34.3 run build
```

The offline acceptance check is explicitly labeled `demo`; live Groq mode uses
one maintenance credential and never silently falls back to offline plans.

## Containers

Configure root `.env` from [.env.example](.env.example) and backend `.env` from
[backend/.env.example](backend/.env.example) if they do not already exist.

```powershell
docker compose up -d postgres mqtt
docker compose up --build -d
```

Stop local Vite/API processes before starting the full container stack on the
same ports. PostgreSQL is exposed only on loopback port 55432 by default.

## External integration boundary

The supplied workspace still lacks `edge_gateway/` and `shared_contracts/`.
Existing MQTT formats have not been replaced. A contract-gated adapter validates
against the supplied schemas once those directories and a field-mapping manifest
are provided. Real MQTT transport was tested using temporary fixture contracts;
that does not establish compatibility with the missing gateway. Synthetic
models, staffing, production rates and policies are demonstration inputs, not
factory calibration.
