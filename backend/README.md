# SafeTwin backend

## Configuration

Use Python 3.11+, preferably 3.12. From this folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test,pipeline]'
```

Copy [.env.example](.env.example) to `.env` only if `.env` does not already exist.
Never overwrite configured secrets. Settings:

| Variable | Purpose |
|---|---|
| `SAFETWIN_DEMO_LOGS_ENABLED=true` | Opt-in local fake log and telemetry HTTP inputs |
| `SAFETWIN_AGENT_MODE=groq` | Real Groq calls; `demo` selects explicit deterministic offline agents |
| `GROQ_API_KEY` | Unified maintenance workflow credential |
| `GROQ_API_KEY_REACTIVE` | Legacy fallback for the maintenance key; proactive monitoring needs no key |
| `SAFETWIN_GROQ_MODEL` | Defaults to `openai/gpt-oss-120b` |
| `SAFETWIN_DATABASE_URL` | PostgreSQL URL; omit for durable local SQLite |
| `SAFETWIN_MODEL_DIR=artifacts` | Per-machine trained models, thresholds and scalers |
| `SAFETWIN_SUPERVISOR_TOKEN` | Bearer token for supervisor mutations; optional only in local demo mode |
| `SAFETWIN_CORS_ORIGINS` | JSON array of allowed frontend origins |

The API is a single process with one priority-queued maintenance worker and an independent alert-only proactive monitor. Do not use
multiple Uvicorn workers against the same incident state. On Windows, use the
included server entry point to select the psycopg-compatible event loop.

## Delivery stages, tests and commands

All commands below run from `backend/`. Start the service with:

```powershell
.\.venv\Scripts\python.exe -m safetwin.serve
```

1. **Simulator data.** In a second terminal:

   ```powershell
   .\.venv\Scripts\python.exe -m safetwin.simulator --warmup
   .\.venv\Scripts\python.exe -m pytest tests/test_demo.py tests/test_missions.py -q
   ```

   Each second: three machine-state logs, nine machine measurement logs, nine
   badge logs and three normalized telemetry samples. Sources include temperature,
   vibration, current/voltage, machine state, presence, motion/fall and battery.
   Original `/api/demo/logs` format is preserved. Rich events use `/api/demo/events`.
   Both are explicit local demo formats, separate from MQTT schema 1.2.

2. **Rules and baseline.** Safety rules run immediately even during model warmup.
   UNKNOWN reports sensor quality, never a confirmed machine fault.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_detector.py -q
   ```

3. **LSTM and ONNX.** Eight features in the order defined in
   [domain.py](src/safetwin/domain.py), 1 Hz, 60-second windows. Gaps of up to
   three seconds are forward-filled; longer gaps are UNKNOWN. Silent inputs
   become UNKNOWN after 30 seconds. `delta_t` in demo data is temperature minus
   ambient temperature; actual gateway mapping must confirm its intended meaning.

   ```powershell
   .\.venv\Scripts\python.exe -m safetwin.models --demo-normal --epochs 8
   .\.venv\Scripts\python.exe -m pytest tests/test_models.py -q
   ```

   Factory normal-only data: use `--csv normal.csv --asset MOTOR_001`. CSV has
   a header and eight ordered numeric feature columns. Raw chronological splits
   are 70/15/15; windows do not cross split boundaries, and the scaler fits only
   training rows. LSTM layers are 64–32–32–64. Thresholds are the per-machine 99th
   validation percentile. Isolation Forest uses the same normal-only split.
   Both are exported to ONNX, and LSTM numerical parity is checked during training.
   Production false-alarm performance is not established by synthetic training.

4. **Orchestrator.** Model deviations create proactive alerts only; WARN/ERROR/CRITICAL logs
   and safety rules enter INCIDENT. One incident per source and five-minute
   window; later evidence can raise priority. A continuing unresolved fault stays one mission across time windows.
   P0 danger/CRITICAL, P1 ERROR/ANOMALY, P2 WARNING. Evidence IDs are retained.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_pipeline.py -q
   ```

5. **Agents.** One priority queue, Groq client, rate limiter and retry policy.
   LangGraph runs Analyzer → Remediation → Policy → Planner. Analyzer and
   Remediation use the LLM; Policy and Planner execute deterministic policy and
   OR-Tools scheduling code. The Planner produces the assigned execution plan. Pydantic
   strictly validates JSON, evidence references and the safety priority floor.
   Provider errors escalate with sanitized codes; there is no silent demo fallback.

   ```powershell
   .\.venv\Scripts\python.exe -m safetwin.verify
   .\.venv\Scripts\python.exe -m safetwin.verify --live-groq
   ```

   The first command uses offline demo agents and synthetic inputs. The second
   makes real calls with the unified maintenance key. Both perform actual model inference, policy,
   twin, scheduling and test supervisor approval in isolated temporary state.
   The blocked-Analyzer test in [test_pipeline.py](tests/test_pipeline.py) proves
   proactive alerts continue independently without agent calls or task creation.

6. **Policy.** [policies.yaml](policies.yaml) contains EXAMPLES to replace with
   factory rules: energy isolation, PPE, authorization, qualification, forbidden
   actions and safe parallel work. Violations return explicit rule IDs.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_policy_schedule.py -q
   ```

7. **Digital twin.** Compare apply-plan versus wait across three machines with
   example downtime, production and energy rates. The critical path estimates
   the best possible duration; the scheduler verifies real availability and
   resource conflicts. Badge checks do not imply machine downtime. Policy/twin
   rejection goes back to Remediation with reasons, at most two retries, then
   ESCALATED. This planning approximation requires factory calibration.

8. **Scheduler and Gantt.** OR-Tools enforces skills, qualifications, shifts,
   availability, parts, dependencies, work-area and technician exclusivity,
   priority-weighted starts and mission deadlines. Remediation mini-tasks can
   use multiple technicians. Independent work areas can overlap only after an
   isolation prerequisite. Shared/exclusive machine work cannot overlap.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_missions.py tests/test_policy_schedule.py -q
   ```

   New tasks are PROPOSED. A supervisor approves the plan before SCHEDULED.
   Absence and new urgent plans replan unlocked work; IN_PROGRESS work is frozen.
   Moving approved work makes it PROPOSED again. Infeasibility and missed mission
   deadlines escalate. Marking a SCHEDULED or IN_PROGRESS task complete requires
   approval and completed dependencies. Completion is persisted and removes the
   task from the UI Gantt, but keeps it in history. All completed mini-tasks resolve
   the mission. Parts are consumed once only.

9. **API and persistence.** REST: incidents/details/approve/reject, logs (source
   and severity filters), predictions, alerts, statistics, technicians/update,
   tasks/start/complete and schedule. `/api/monitor` is the complete UI projection.
   `/ws` emits `log.new`, `prediction.new`, `alert.new`, `incident.updated`,
   `agent.step`, `schedule.updated`, plus snapshot/heartbeat/resync messages.
   PostgreSQL stores transactional JSONB snapshots; SQLite is the local alternative.
   Restart reloads state and requeues interrupted workflows.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q
   # After starting root Compose postgres and mqtt services:
   .\.venv\Scripts\python.exe -m safetwin.verify_services
   ```

   Service verification creates and drops a dedicated acceptance database and
   uses temporary fixture contracts. It verifies real MQTT transport, raw-payload
   preservation and PostgreSQL reload. It does not validate missing actual gateway
   contracts. It needs the root `.env` PostgreSQL password and local port 55432.

## Actual gateway integration

The provided workspace lacks `edge_gateway/` and `shared_contracts/`. Add those
existing directories without replacing their message formats. Copy
[manifest.example.json](contracts/manifest.example.json) to a local manifest;
reference the actual schemas and map normalized internal fields to existing
payload paths. Set `SAFETWIN_MQTT_HOST`, `SAFETWIN_CONTRACTS_DIR` and
`SAFETWIN_CONTRACT_MANIFEST`. The adapter subscribes to
`safetwin/v1/+/telemetry` and `safetwin/v1/+/logs`, validates inputs and publishes
the specified prediction payload to `safetwin/v1/{asset_id}/prediction`.
Invalid/mismatched topics or schemas are rejected. The log schema in
[logs.proposed.schema.json](contracts/logs.proposed.schema.json) is a proposal
only, to consider if the supplied contracts define no existing log schema.

## Technical references

- [Groq model and JSON capabilities](https://console.groq.com/docs/model/openai/gpt-oss-120b)
- [Groq structured output guidance](https://console.groq.com/docs/structured-outputs)
- [LangGraph StateGraph reference](https://reference.langchain.com/python/langgraph/graph/state/StateGraph)

## Proactive monitor boundary

The proactive monitor produces notifications only. Model-only warnings never
create maintenance tasks or call Groq. Safety rules and actionable fault logs
enter the unified Analyzer → Remediation → Policy → Planner workflow. Existing
predictive missions are archived and their unstarted tasks superseded; any work
already in progress is retained as a maintenance incident. Task history is preserved.
