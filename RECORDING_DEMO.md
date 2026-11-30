# SafeTwin recording demo

## Dashboard buttons

Use **Start demo** on the dashboard to run the scenario directly in the backend; a separate simulator terminal is no longer required. **Reset demo** asks for confirmation, stops the stream, and clears saved demo history, tasks, predictions, and detector windows. It waits for Start again. Do not run the standalone simulator at the same time as the dashboard demo.

The LSTM panel shows whether each machine's ONNX model is loaded and its latest anomaly score and threshold. A loaded model with a finite score confirms inference is running. The models are trained on synthetic normal data; this does not establish accuracy on factory equipment.

The terminal commands below remain an alternative to the dashboard buttons.

The dashboard and backend must be running. Start with clean demo history and no other simulator process. This scenario uses fake data and real configured Groq agents. It does not auto-approve maintenance work.

Start your screen recorder on http://localhost:8443, then run this in PowerShell:

```powershell
cd "C:\Users\dell\Desktop\SafeTwin Safety Platform\backend"
.\.venv\Scripts\python.exe -m safetwin.simulator --recording --start-delay 10
```

The initial delay gives you ten seconds to return to the dashboard. A 60-second historical normal telemetry warmup then prepares the detector; it is not a real-time wait.

| Time after warmup | What to show |
| --- | --- |
| 0–10 seconds | Normal raw machine logs, temperature, electrical signals, vibration, and three worker badges. |
| From 10 seconds | MOTOR_001 develops model drift. A proactive alert appears when the detector threshold is crossed. Exact detection time depends on the model window. This creates no tasks. |
| From 30 seconds | MOTOR_002 overheats and exceeds its current limit. A P0 maintenance incident automatically enters the agent workflow. |
| Following the incident | Show Analyzer, Remediation, Policy, and Planner activity. Expand Agent activity entries to show evidence and generated output. Groq response times vary; deterministic stages may finish between dashboard refreshes. |
| Plan ready | Show the mini-tasks, assigned technicians, dependency order, safety results, and PROPOSED Gantt bars. |
| Supervisor action | Click Approve plan. Show SCHEDULED tasks. Complete tasks in dependency order with Mark complete; completed tasks leave Gantt and remain in Completed tasks history. Only report actual work complete in a real deployment. |

One raw log arrives every second. Telemetry arrives every second. The scenario holds the fault instead of cycling through extra machine and worker-fall incidents, keeping the video focused on one maintenance mission. The fake fault remains present even after task completion; completion does not repair simulated telemetry.

Press Ctrl+C in the simulator terminal to stop sending data after recording. More than 30 seconds without telemetry will correctly show UNKNOWN.

Validated with the isolated real-Groq acceptance command:

```powershell
.\.venv\Scripts\python.exe -m safetwin.verify --live-groq
```

The preparation check passed with one proactive alert, one P0 incident, five scheduled tasks, and no policy/twin/scheduling failures. This isolated check approves its own test plan; the dashboard recording requires your approval. LLM-generated task counts and wording can vary across runs.
