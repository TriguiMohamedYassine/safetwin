# Run SafeTwin on another computer

## Recommended: Docker Desktop / Docker Compose

Install Git and Docker Desktop (Windows/macOS) or Docker Engine with Compose v2 (Linux). Start Docker. Allow several GB for Python, PyTorch and container images. A CPU is sufficient; no GPU is required. Internet is needed for dependencies and real Groq agents.

Clone the repository. The current image and demo video are regular Git files, so Git LFS is not required for this checkout. The following commands work in PowerShell and bash. Run each command separately.

```sh
git clone https://github.com/TriguiMohamedYassine/safetwin.git
cd safetwin
```

```sh
cp .env.example .env
cp backend/.env.example backend/.env
```

Only copy these files on the first setup; do not overwrite configured credentials. Edit the root `.env` and choose a new URL-safe `POSTGRES_PASSWORD` (letters and numbers work). Add `SAFETWIN_AGENT_MODE=groq` for real agents, or `SAFETWIN_AGENT_MODE=demo` for explicitly simulated offline agents.

Edit `backend/.env`: set `GROQ_API_KEY` to your own Groq API key when using real agents. Do not add quotes around the key. Do not share or commit `.env` files. Compose enables demo ingestion and selects PostgreSQL automatically; you do not need a host database URL. For a local personal demo, leave the supervisor token empty. If you set one, enter it in both dashboard authorization fields when performing demo or supervisor actions.

Build the application images:

```sh
docker compose build backend frontend
```

Train the three LSTM models once, using synthetic normal data. The source repository excludes generated model binaries; this step creates them in `backend/artifacts` on your computer. Training can take several minutes. The `--user root` option allows the one-off training process to write the bind-mounted model directory on Linux.

```sh
docker compose run --rm --no-deps --user root backend python -m safetwin.models --demo-normal --epochs 8
```

Start the services:

```sh
docker compose up -d postgres mqtt backend frontend
docker compose ps
```

Open http://localhost:8443. API documentation is at http://localhost:8000/docs. Ports 8443, 8000, 55432 and 1883 must be available. Do not run local development servers on the same ports at the same time.

## Use the demo

1. Click **Reset demo**, then confirm, if you want to clear previous demo history.
2. Click **Start demo**. It warms the detector with historical normal samples, then sends **one raw log per second** across machine and badge sources. Machine telemetry is also sampled at 1 Hz.
3. At 10 seconds, MOTOR_001 develops model drift; the independent proactive monitor produces an alert when its threshold is crossed.
4. At 30 seconds, MOTOR_002 develops overheating and overcurrent. A P0 incident automatically runs Analyzer → Remediation → Policy → Planner.
5. Inspect evidence, mini-tasks, assigned technicians, and the proposed Gantt. Click **Approve plan** to schedule the tasks. Finish prerequisites before clicking **Mark complete** on their dependants. Completed tasks leave Gantt and remain in history.
6. **Reset demo** stops the stream and clears demo state; it waits for Start again. It preserves model files and credentials.

The LSTM panel must show all three models loaded and finite anomaly scores after warmup. These are real ONNX LSTM inference scores, but the training data, factory policies, technicians and twin parameters are examples. Accuracy on real equipment has not been established. Offline `demo` agents are deterministic examples; Groq mode makes real API calls and may report rate limits or service failures.

Do not also start the standalone simulator while the dashboard demo is running. It is behind an optional Compose profile to prevent duplicate streams.

## Stop, restart, and troubleshoot

```sh
docker compose stop
docker compose up -d postgres mqtt backend frontend
docker compose logs --tail 100 backend
docker compose logs --tail 50 frontend
```

Stopping preserves the database. Starting services does not automatically start fake data: click Start demo. If models are missing, run the training command, then `docker compose restart backend`. If agents fail, check your key, Groq account quota, internet connection, and backend logs. Never paste credentials into screenshots or issues.

## Alternative: local Windows development

Install Python 3.12, Node.js 22, Git, and pnpm 10.34.3. Docker is optional for this route: the backend uses SQLite unless you configure a PostgreSQL URL.

From the repository root in PowerShell:

```powershell
Copy-Item backend/.env.example backend/.env
py -3.12 -m venv backend/.venv
cd backend
.\.venv\Scripts\python.exe -m pip install -e '.[test,pipeline]'
.\.venv\Scripts\python.exe -m safetwin.models --demo-normal --epochs 8
```

Edit `backend/.env`: set `SAFETWIN_DEMO_LOGS_ENABLED=true`, `SAFETWIN_AGENT_MODE=groq`, and your `GROQ_API_KEY`. For offline agents use `SAFETWIN_AGENT_MODE=demo`. Leave `SAFETWIN_DATABASE_URL` commented to use SQLite.

Start the backend from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m safetwin.serve
```

In another PowerShell terminal, from the repository root:

```powershell
cd frontend
corepack pnpm@10.34.3 install --frozen-lockfile
corepack pnpm@10.34.3 run dev
```

If Corepack is unavailable, install pnpm 10.34.3 using `npm install --global pnpm@10.34.3`, then use `pnpm` in place of `corepack pnpm@10.34.3`. Open the dashboard and click Start demo. No simulator terminal is required. On Linux/macOS use `python3.12 -m venv backend/.venv` and `./.venv/bin/python` from `backend/` instead of Windows executable paths.

## Tests (local installation)

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m safetwin.verify
# Optional: uses real Groq calls, in isolated temporary state
.\.venv\Scripts\python.exe -m safetwin.verify --live-groq
```

From `frontend/`:

```powershell
node --experimental-strip-types --test tests/*.test.mjs
corepack pnpm@10.34.3 exec tsc --noEmit
corepack pnpm@10.34.3 run build
```

## Included and excluded files

The source, example settings, example policies, fake-data files, and setup guides are shared. Dependencies, virtual environments, real credentials, saved runtime history, generated models and temporary recording tools are excluded. Models must be trained after cloning. The originally requested `edge_gateway/` and `shared_contracts/` were not supplied; the current demo works without them. Real IoT integration still requires their actual schema 1.2 contracts.
