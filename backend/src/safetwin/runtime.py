import asyncio
import copy
from datetime import datetime, timedelta
from collections import deque

from safetwin.agents import DemoProvider, GroqProvider, build_workflow
from safetwin.detector import Detector
from safetwin.domain import ASSETS, Plan, Technician, now, uid
from safetwin.logwindow import build_log_window
from safetwin.report import build_report, sort_reports
from safetwin.models import Scorer
from safetwin.monitor import MonitorStore
from safetwin.policy import PolicyValidator
from safetwin.proactive import ProactiveMonitor
from safetwin.scheduler import allocate, seed_technicians
from safetwin.storage import Repository
from safetwin.twin import DigitalTwin


class Runtime:
    def __init__(self, settings, providers=None):
        self.settings = settings
        self.store = MonitorStore()
        self.detector = Detector(Scorer(settings.model_dir))
        self.policy = PolicyValidator(settings.policies_file)
        self.twin = DigitalTwin()
        self.repository = Repository(settings)
        self.incidents, self.tasks, self.predictions = {}, {}, {}
        self.technicians = seed_technicians()
        self.inventory = {"bearing": 4, "sensor": 3, "fuse": 5}
        self.badges = {}
        self.last_telemetry_arrival = {}
        self.steps, self.alerts = deque(maxlen=300), deque(maxlen=300)
        self.queues = {"RESPONSE": asyncio.PriorityQueue()}
        self.proactive = ProactiveMonitor(settings.incident_window_s)
        self.worker_status = {kind: "IDLE" for kind in self.queues}
        self.clients = set()
        self.lock = asyncio.Lock()
        self.running = []
        self.sequence = 0
        self.persistence_error = None
        if settings.agent_mode not in {"demo", "groq"}:
            raise ValueError("SAFETWIN_AGENT_MODE must be groq or demo")
        key = settings.groq_api_key or settings.groq_api_key_reactive
        self.providers = {"RESPONSE": (providers.get("RESPONSE") or providers.get("INCIDENT"))} if providers else {
            "RESPONSE": DemoProvider() if settings.agent_mode == "demo" else GroqProvider(key, settings.groq_model, settings.agent_min_interval_s)}

    async def start(self):
        await self.repository.open()
        state = await self.repository.load()
        if state:
            self.incidents = state.get("incidents", {})
            self.tasks = state.get("tasks", {})
            self.predictions = state.get("predictions", {})
            self.technicians = {**self.technicians, **state.get("technicians", {})}
            self.inventory = state.get("inventory", self.inventory)
            self.badges = state.get("badges", {})
            for log in state.get("logs", []):
                self.store.logs[log["id"]] = log
            self.steps.extend(state.get("steps", []))
            self.alerts.extend(state.get("alerts", []))
            for alert in state.get("proactive_alerts", []):
                self.proactive.alerts[alert["dedup_key"]] = alert
            for incident in self.incidents.values():
                if incident["kind"] == "PREDICTION":
                    if any(t["incident_id"] == incident["id"] and t["status"] == "IN_PROGRESS" for t in self.tasks.values()):
                        incident["kind"] = "INCIDENT"
                        incident["migration_note"] = "Existing in-progress maintenance retained in unified response"
                    else:
                        for task in self.tasks.values():
                            if task["incident_id"] == incident["id"] and task["status"] in {"PROPOSED", "SCHEDULED"}:
                                task["status"] = "SUPERSEDED"
                        incident["status"] = "ARCHIVED_PROACTIVE"
                        key = "legacy:" + incident["id"]
                        self.proactive.alerts.setdefault(key, {"id": incident["id"], "dedup_key": key,
                            "asset_id": incident["asset_id"], "timestamp": incident["timestamp"], "kind": "PROACTIVE",
                            "priority": incident["priority"], "status": "HISTORICAL", "message": incident["summary"], "creates_tasks": False})
                        continue
                if incident["status"] in {"QUEUED", "PROCESSING"}:
                    incident["status"] = "QUEUED"
                    self.enqueue(incident)
        self.running = [asyncio.create_task(self.worker(kind)) for kind in self.queues]
        self.running.append(asyncio.create_task(self.housekeeping()))

    async def close(self):
        for task in self.running:
            task.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        await self.persist()
        await asyncio.gather(*(provider.close() for provider in self.providers.values()))
        await self.repository.close()

    async def reset_demo(self):
        for task in self.running:
            task.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        async with self.lock:
            await self.repository.save({})
            fresh = Runtime(self.settings, providers=self.providers)
            for name in ("store", "detector", "incidents", "tasks", "predictions", "technicians", "inventory",
                         "badges", "last_telemetry_arrival", "steps", "alerts", "queues", "proactive", "worker_status", "sequence", "persistence_error"):
                setattr(self, name, getattr(fresh, name))
            self.event("resync.required", {})
        self.running = [asyncio.create_task(self.worker(kind)) for kind in self.queues]
        self.running.append(asyncio.create_task(self.housekeeping()))

    def event(self, event_type, payload):
        event = {"id": uid(), "type": event_type, "timestamp": now().isoformat(), "data": payload}
        for queue in tuple(self.clients):
            if queue.full():
                # Force a snapshot reconnect instead of silently losing events.
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "resync.required", "data": {}})
                self.clients.discard(queue)
            else:
                queue.put_nowait(event)

    def enqueue(self, incident):
        self.sequence += 1
        self.queues["RESPONSE"].put_nowait((incident["priority"], self.sequence, incident["id"], incident["revision"]))

    RULE_CATEGORIES = {"TEMP_DANGER": "temperature", "CURRENT_DANGER": "electrical",
                       "VOLTAGE_WARNING": "electrical", "VIBRATION_WARNING": "vibration"}
    FEATURE_CATEGORIES = {"temperature": "temperature", "delta_t": "temperature", "ambient_temperature": "temperature",
                          "vibration_rms": "vibration", "vibration_peak": "vibration", "current": "electrical", "voltage": "electrical"}

    def log_window(self, asset, end, trigger_id=None, rules=(), features=(), window_s=120):
        """Last minutes of this asset's logs, filtered to what explains the incident."""
        focus = {self.RULE_CATEGORIES[r] for r in rules if r in self.RULE_CATEGORIES}
        focus |= {self.FEATURE_CATEGORIES[f] for f in (features or [])[:3] if f in self.FEATURE_CATEGORIES}
        return build_log_window(list(self.store.logs.values()), asset, end, trigger_id=trigger_id,
                                window_s=window_s, focus=focus)

    def incident(self, asset, timestamp, kind, priority, summary, evidence, sensor=False, rules=None, log_window=None):
        if kind != "INCIDENT":
            raise ValueError("Proactive observations must use the alert-only monitor")
        slot = int(timestamp.timestamp()) // self.settings.incident_window_s
        key = f"{asset}:{slot}"
        existing = next((item for item in self.incidents.values() if item["dedup_key"] == key and item["kind"] == "INCIDENT"), None)
        if existing is None:
            # A continuing unresolved fault remains one mission when a clock
            # window rolls over. Otherwise repeated samples create duplicate work.
            existing = next((item for item in reversed(list(self.incidents.values()))
                             if item["asset_id"] == asset and item["kind"] == "INCIDENT"
                             and item["status"] not in {"RESOLVED", "REJECTED", "CLOSED", "ARCHIVED_PROACTIVE"}), None)
        if existing:
            existing["last_seen"] = timestamp.isoformat()
            if evidence not in existing["evidence_ids"]:
                existing["evidence_ids"] = (existing["evidence_ids"] + [evidence])[-200:]
            upgrade = priority < existing["priority"] or (existing["sensor_check"] and not sensor)
            if not upgrade:
                return existing
            existing.update(priority=min(priority, existing["priority"]), kind="INCIDENT",
                            summary=summary, sensor_check=sensor, revision=existing["revision"]+1,
                            status="QUEUED", rules=list(set(existing["rules"] + (rules or []))))
            if log_window:
                existing["log_window"] = log_window
                existing["evidence_ids"] = list(dict.fromkeys(existing["evidence_ids"] + [l["id"] for l in log_window["logs"]]))[-200:]
            existing.pop("failure_reasons", None)
            # An upgraded safety incident invalidates unstarted work and approval.
            for task in self.tasks.values():
                if task["incident_id"] == existing["id"] and task["status"] in {"PROPOSED", "SCHEDULED"}:
                    task["status"] = "SUPERSEDED"
            item = existing
        else:
            item = {"id": uid(), "dedup_key": key, "timestamp": timestamp.isoformat(), "asset_id": asset,
                    "kind": kind, "priority": priority, "summary": summary,
                    "evidence_ids": list(dict.fromkeys([l["id"] for l in log_window["logs"]] + [evidence])) if log_window else [evidence],
                    "log_window": log_window,
                    "status": "QUEUED", "revision": 1, "sensor_check": sensor, "rules": rules or [],
                    "generated_by": self.settings.agent_mode, "analysis": None, "plan": None, "policy": None, "twin": None}
            self.incidents[item["id"]] = item
            for warning in self.proactive.confirm(asset, item["id"], timestamp):
                self.event("alert.new", copy.deepcopy(warning))
            alert = {"id": uid(), "incident_id": item["id"], "priority": priority, "asset_id": asset, "timestamp": now().isoformat(), "message": summary}
            self.alerts.appendleft(alert)
            self.event("alert.new", alert)
        self.enqueue(item)
        self.event("incident.updated", copy.deepcopy(item))
        return item

    async def ingest_logs(self, logs, raw=None):
        async with self.lock:
            accepted = []
            for log in logs:
                if self.store.receive([log]):
                    row = self.store.logs[log.id]
                    if raw is not None:
                        row["raw"] = raw
                    if row.get("source_type") == "worker_badge":
                        badge = self.badges.setdefault(log.asset_id, {"id": log.asset_id})
                        badge.update(getattr(log, "values", None) or row["raw"].get("values", {}), last_seen=row["timestamp"])
                    accepted.append(row)
                    self.event("log.new", row)
                    if log.level in {"WARN", "ERROR", "CRITICAL"}:
                        priority = {"WARN": "P2", "ERROR": "P1", "CRITICAL": "P0"}[log.level]
                        self.incident(log.asset_id, log.timestamp, "INCIDENT", priority, log.message, log.id,
                                      sensor=getattr(log, "source_type", "machine") == "worker_badge",
                                      log_window=self.log_window(log.asset_id, log.timestamp, trigger_id=log.id))
            return len(accepted)

    async def ingest_telemetry(self, sample):
        async with self.lock:
            self.last_telemetry_arrival[sample.asset_id] = now()
            result = self.detector.ingest(sample)
            if result:
                self.handle_prediction(sample.asset_id, result)
            return result

    def handle_prediction(self, asset, result):
        payload = result.model_dump(mode="json")
        self.predictions[asset] = payload
        self.event("prediction.new", {"asset_id": asset, **payload})
        for alert in self.proactive.observe(asset, result):
            self.event("alert.new", copy.deepcopy(alert))
        evidence = f"prediction:{asset}:{payload['timestamp']}"
        if result.status in {"WARNING", "ANOMALY"}:
            danger = any(r in {"TEMP_DANGER", "CURRENT_DANGER"} for r in result.rule_triggered)
            priority = "P0" if danger else "P1" if result.status == "ANOMALY" else "P2"
            if result.rule_triggered:
                self.incident(asset, result.timestamp, "INCIDENT", priority, f"{result.status}: {', '.join(result.rule_triggered)}", evidence, rules=result.rule_triggered,
                              log_window=self.log_window(asset, result.timestamp, rules=result.rule_triggered, features=result.top_features))
        elif result.status == "UNKNOWN" and result.data_quality == "SILENT" and self.detector.samples[asset]:
            self.incident(asset, result.timestamp, "INCIDENT", "P2", "Sensor check: telemetry silent for over 30 seconds", evidence, sensor=True,
                          log_window=self.log_window(asset, result.timestamp))

    async def step(self, incident_id, kind, role, status, output):
        item = {"id": uid(), "incident_id": incident_id, "system": kind, "role": role,
                "status": status, "output": output, "timestamp": now().isoformat(), "provider": self.settings.agent_mode}
        self.steps.appendleft(item)
        self.event("agent.step", item)

    async def worker(self, kind):
        queue = self.queues[kind]
        while True:
            _, _, id, revision = await queue.get()
            try:
                async with self.lock:
                    item = self.incidents[id]
                    if item["revision"] != revision or item["kind"] != "INCIDENT" or item["status"] != "QUEUED":
                        continue
                    item["status"] = "PROCESSING"
                    detected = datetime.fromisoformat(item["timestamp"])
                    previous = item.get("log_window") or {}
                    fresh = self.log_window(item["asset_id"], max(now(), detected), trigger_id=previous.get("trigger_log_id"),
                                            rules=item.get("rules", []), features=(self.predictions.get(item["asset_id"]) or {}).get("top_features"),
                                            window_s=min(600, 120 + max(0, int((now() - detected).total_seconds()))))
                    if fresh["selected_count"] >= previous.get("selected_count", 0):
                        item["log_window"] = fresh
                        item["evidence_ids"] = list(dict.fromkeys(item["evidence_ids"] + [l["id"] for l in fresh["logs"]]))[-200:]
                    context = {"incident": copy.deepcopy(item), "inventory": self.inventory.copy()}
                    self.worker_status[kind] = "RUNNING"
                    self.event("incident.updated", copy.deepcopy(item))

                window = context["incident"].get("log_window") or {}
                await self.step(id, kind, "Detector", "COMPLETED", {
                    "trigger": context["incident"]["summary"], "asset_id": item["asset_id"], "priority": item["priority"],
                    "window_seconds": window.get("window_seconds"), "logs_in_window": window.get("total_in_window", 0),
                    "logs_kept": window.get("selected_count", 0), "logs_filtered_out": window.get("filtered_out_count", 0),
                    "kept_log_ids": [entry["id"] for entry in window.get("logs", [])]})

                def simulate(plan, analysis):
                    return self.twin.compare(plan, item["asset_id"], item["priority"], self.predictions,
                                             samples=self.detector.samples, analysis=analysis, sensor_check=item["sensor_check"])

                async def validate(plan, analysis=None):
                    policy = self.policy.validate(plan)
                    twin = simulate(plan, analysis) if policy["passed"] else {"passed": False, "reasons": []}
                    return {"passed": policy["passed"] and twin["passed"],
                            "reasons": policy["violated_rule_ids"] + twin.get("reasons", []),
                            "details": policy.get("details", []) + [f"DIGITAL_TWIN {d}" for d in twin.get("details", [])],
                            "policy": policy, "twin": twin}

                async def planner(state):
                    async with self.lock:
                        if item["revision"] != revision:
                            return {"passed": False, "reasons": ["SUPERSEDED_REVISION"]}
                        plan = Plan.model_validate(state["plan"])
                        item["analysis"] = state["analysis"]
                        item["priority"] = min(item["priority"], state["analysis"]["priority"])
                        item["plan"] = state["plan"]
                        item["policy"] = self.policy.validate(plan)
                        item["twin"] = simulate(plan, state["analysis"])
                        ids = {task.id: uid() for task in plan.tasks}
                        for task in plan.tasks:
                            data = task.model_dump()
                            data.update(id=ids[task.id], dependencies=[ids[d] for d in task.dependencies],
                                        incident_id=id, asset_id=item["asset_id"], priority=item["priority"], status="PROPOSED",
                                        plan_revision=revision, start=None, end=None, technician_id=None,
                                        deadline=(datetime.fromisoformat(item["timestamp"]) + timedelta(minutes=plan.deadline_minutes)).isoformat())
                            self.tasks[data["id"]] = data
                        scheduling = await self.replan()
                        related = [t for t in self.tasks.values() if t["incident_id"] == id and t.get("plan_revision") == revision]
                        if scheduling["passed"] and any(t["status"] == "ESCALATED" for t in related):
                            scheduling = {"passed": False, "reason": "MISSION_DEADLINE_MISSED"}
                        if not scheduling["passed"]:
                            for task in related:
                                if task["status"] == "PROPOSED":
                                    task["status"] = "ESCALATED"
                            item.update(status="ESCALATED", failure_reasons=[scheduling["reason"]])
                            return {"passed": False, "reasons": [scheduling["reason"]]}
                        item["status"] = "AWAITING_APPROVAL"
                        item["execution_plan"] = {"tasks": copy.deepcopy(related), "approval_required": True,
                                                  "deadline_minutes": plan.deadline_minutes}
                        item.pop("failure_reasons", None)
                        return {"passed": True, "reasons": [], "tasks": related, "approval_required": True}

                flow = build_workflow(self.providers[kind], validate,
                                      lambda role, status, output: self.step(id, kind, role, status, output), planner)
                result = await flow.ainvoke({"context": context, "retries": 0, "reasons": []})
                async with self.lock:
                    if item["revision"] != revision:
                        continue
                    if not result["passed"]:
                        item["analysis"] = result["analysis"]
                        item["plan"] = result["plan"]
                        plan = Plan.model_validate(result["plan"])
                        item["policy"] = self.policy.validate(plan)
                        item["twin"] = simulate(plan, result.get("analysis"))
                        item.update(status="ESCALATED", failure_reasons=result["reasons"])
                    self.event("incident.updated", copy.deepcopy(item))
            except asyncio.CancelledError:
                raise
            except Exception as error:
                async with self.lock:
                    if id in self.incidents and self.incidents[id]["revision"] == revision:
                        code = str(error) if type(error).__name__ == "AgentFailure" else type(error).__name__
                        self.incidents[id].update(status="ESCALATED", failure_reasons=[code])
                        self.event("incident.updated", copy.deepcopy(self.incidents[id]))
                        await self.step(id, kind, "System", "FAILED", {"reason": code})
            finally:
                self.worker_status[kind] = "IDLE"
                queue.task_done()


    async def replan(self):
        expired = {task["incident_id"] for task in self.tasks.values() if task["status"] in {"PROPOSED", "SCHEDULED"}
                   and task.get("deadline") and datetime.fromisoformat(task["deadline"]) <= now()}
        for id in expired:
            self.incidents[id].update(status="ESCALATED", failure_reasons=["MISSION_DEADLINE_MISSED"])
            for task in self.tasks.values():
                if task["incident_id"] == id and task["status"] in {"PROPOSED", "SCHEDULED"}:
                    task["status"] = "ESCALATED"
            self.event("incident.updated", copy.deepcopy(self.incidents[id]))
        result = await asyncio.to_thread(allocate, copy.deepcopy(self.tasks), copy.deepcopy(self.technicians), self.inventory.copy())
        if result["passed"]:
            for id, assignment in result["assignments"].items():
                task = self.tasks[id]
                if task["status"] == "IN_PROGRESS":
                    continue
                moved = any(task.get(key) != value for key, value in assignment.items())
                task.update(assignment)
                if moved and task["status"] == "SCHEDULED":
                    task["status"] = "PROPOSED"
                    self.incidents[task["incident_id"]]["status"] = "AWAITING_APPROVAL"
            self.event("schedule.updated", list(self.tasks.values()))
        return result

    async def decision(self, id, approve):
        async with self.lock:
            incident = self.incidents[id]
            if incident["status"] != "AWAITING_APPROVAL":
                raise ValueError("Incident is not awaiting approval")
            related = [task for task in self.tasks.values() if task["incident_id"] == id and task["status"] == "PROPOSED"]
            if approve:
                if not related:
                    raise ValueError("No proposed tasks")
                if not (incident["policy"]["passed"] and incident["twin"]["passed"]):
                    raise ValueError("Validation required")
                result = await self.replan()
                if not result["passed"]:
                    incident.update(status="ESCALATED", failure_reasons=[result["reason"]])
                    raise ValueError(result["reason"])
            for task in related:
                task["status"] = "SCHEDULED" if approve else "REJECTED"
            incident["status"] = "SCHEDULED" if approve else "REJECTED"
            self.event("incident.updated", copy.deepcopy(incident))
            self.event("schedule.updated", list(self.tasks.values()))
        await self.persist()
        return incident

    async def persist(self):
        async with self.lock:
            payload = copy.deepcopy({"incidents": self.incidents, "tasks": self.tasks, "predictions": self.predictions,
                                     "technicians": self.technicians, "inventory": self.inventory,
                                     "badges": self.badges,
                                     "proactive_alerts": self.proactive.snapshot(),
                                     "logs": list(self.store.logs.values()), "steps": list(self.steps), "alerts": list(self.alerts)})
            try:
                await self.repository.save(payload)
                self.persistence_error = None
            except Exception:
                self.persistence_error = "PERSISTENCE_UNAVAILABLE"

    async def housekeeping(self):
        while True:
            await asyncio.sleep(1)
            async with self.lock:
                for asset in ASSETS:
                    # Wait for a real sample before declaring a sensor silent.
                    if self.detector.samples[asset] and (now() - self.last_telemetry_arrival.get(asset, self.detector.samples[asset][-1].timestamp)).total_seconds() > 30:
                        prediction = self.detector.evaluate(asset, now())
                        if prediction:
                            self.handle_prediction(asset, prediction)
            await self.persist()

    def reports(self):
        generated = now().isoformat()
        proactive = self.proactive.snapshot()
        tasks = list(self.tasks.values())
        steps = list(self.steps)
        return sort_reports([build_report(incident, tasks, steps, proactive, generated)
                             for incident in self.incidents.values() if incident["kind"] == "INCIDENT"])

    def snapshot(self):
        base = self.store.snapshot()
        base.pop("predictive", None)
        base.pop("reactive", None)
        base.update(workflow=self.worker_status["RESPONSE"], proactive="MONITORING",
                    proactive_alerts=self.proactive.snapshot(),
                    detections=[i for i in self.incidents.values() if i["kind"] == "INCIDENT"][-200:], predictions=self.predictions,
                    tasks=list(self.tasks.values()), technicians=list(self.technicians.values()),
                    agent_steps=[step for step in self.steps if step["system"] == "RESPONSE"], alerts=list(self.alerts), agent_mode=self.settings.agent_mode,
                    queue_depths={kind: queue.qsize() for kind, queue in self.queues.items()},
                    badges=list(self.badges.values()), reports=self.reports()[:100],
                    telemetry={asset: self.detector.samples[asset][-1].model_dump(mode="json")
                               for asset in ASSETS if self.detector.samples[asset]},
                    persistence="postgresql" if self.repository.pool else "sqlite", persistence_error=self.persistence_error)
        return base
