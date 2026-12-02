import asyncio
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from safetwin.config import Settings
from safetwin.domain import Telemetry, Technician, now, uid
from safetwin.monitor import DemoBatch, DemoEvents
from safetwin.mqtt import Gateway
from safetwin.runtime import Runtime
from safetwin.demo import DemoController


class Decision(BaseModel):
    reason: str = Field(default="Supervisor decision", max_length=500)


def create_app(settings: Settings | None = None, providers=None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        runtime = Runtime(settings, providers)
        app.state.runtime = runtime
        app.state.demo = DemoController(runtime)
        gateway = Gateway(settings, runtime)
        app.state.gateway = gateway
        await runtime.start()
        try:
            await gateway.start()
            yield
        finally:
            await app.state.demo.stop()
            await gateway.close()
            await runtime.close()

    app = FastAPI(title="SafeTwin API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                       allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type", "Authorization"])

    def authorize(request):
        if settings.supervisor_token:
            expected = "Bearer " + settings.supervisor_token.get_secret_value()
            if not secrets.compare_digest(request.headers.get("authorization", ""), expected):
                raise HTTPException(403, "Supervisor authorization required")
        elif not settings.demo_logs_enabled:
            raise HTTPException(503, "Configure SAFETWIN_SUPERVISOR_TOKEN")

    def demo():
        if not settings.demo_logs_enabled:
            raise HTTPException(404, "Demo ingestion disabled")

    @app.get("/health/live")
    async def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready(request: Request):
        runtime = request.app.state.runtime
        gateway = request.app.state.gateway
        integrated = gateway.connected
        keys = all(getattr(provider, "client", None) for provider in runtime.providers.values()) if settings.agent_mode == "groq" else settings.demo_logs_enabled
        usable = not runtime.persistence_error and keys and (settings.demo_logs_enabled or integrated)
        return JSONResponse(status_code=200 if usable else 503, content={
            "status": "ready" if usable else "not_ready",
            "mode": settings.agent_mode, "database": "postgresql" if runtime.repository.pool else "sqlite_demo",
            "integration": {**settings.integration_status, "mqtt_ingestion_enabled": integrated,
                            "status": "connected" if integrated else "demo_http" if settings.demo_logs_enabled else "pending_contract_integration"}})

    @app.get("/api/system")
    async def system(request: Request):
        return {"service": "safetwin-backend", "implementation_stage": "pipeline", "assets": ["MOTOR_001", "MOTOR_002", "MOTOR_003"],
                "maintenance_agents": ["Detector", "Analyzer", "Remediation", "Policy", "Planner"], "proactive_mode": "alerts_only",
                "agent_mode": settings.agent_mode, "integration": settings.integration_status,
                "models": list(request.app.state.runtime.detector.scorer.models),
                "gateway": {"connected": request.app.state.gateway.connected, "reason": request.app.state.gateway.reason, "errors": request.app.state.gateway.errors}}

    @app.get("/api/monitor")
    async def monitor(request: Request):
        runtime = request.app.state.runtime
        return {**runtime.snapshot(), "demo": request.app.state.demo.snapshot(),
                "lstm": {"engine": "ONNX Runtime", "model_version": runtime.detector.scorer.version,
                         "machines": {asset: {"loaded": runtime.detector.scorer.available(asset),
                                      "last_prediction": runtime.predictions.get(asset)} for asset in ["MOTOR_001", "MOTOR_002", "MOTOR_003"]}}}

    @app.post("/api/demo/start")
    async def start_demo(request: Request):
        demo()
        authorize(request)
        controller = request.app.state.demo
        async with controller.lock:
            controller.start()
            return controller.snapshot()

    @app.post("/api/demo/reset")
    async def reset_demo(request: Request):
        demo()
        authorize(request)
        controller = request.app.state.demo
        if request.app.state.gateway.connected:
            raise HTTPException(409, "Disconnect live MQTT ingestion before resetting demo data")
        async with controller.lock:
            await controller.stop()
            await request.app.state.runtime.reset_demo()
            controller.generation = uid()
            controller.tick = 0
            return controller.snapshot()

    @app.post("/api/demo/logs", status_code=202)
    async def receive_demo_logs(batch: DemoBatch, request: Request):
        demo()
        count = await request.app.state.runtime.ingest_logs(batch.logs)
        return {"accepted": count, "simulated": True}

    @app.post("/api/demo/telemetry", status_code=202)
    async def receive_demo_telemetry(sample: Telemetry, request: Request):
        demo()
        if abs((sample.timestamp - now()).total_seconds()) > 180:
            raise HTTPException(422, "Demo telemetry timestamp outside accepted 180-second range")
        result = await request.app.state.runtime.ingest_telemetry(sample)
        return {"prediction": result.model_dump(mode="json") if result else None, "simulated": True}

    @app.post("/api/demo/events", status_code=202)
    async def receive_demo_events(batch: DemoEvents, request: Request):
        demo()
        return {"accepted": await request.app.state.runtime.ingest_logs(batch.logs), "simulated": True}

    @app.get("/api/incidents")
    async def incidents(request: Request):
        return [item for item in request.app.state.runtime.incidents.values() if item["kind"] == "INCIDENT"]

    @app.get("/api/reports")
    async def reports(request: Request):
        """One report per incident, most critical first (CRITICAL, HIGH, NORMAL, LOW), newest first within a level."""
        return request.app.state.runtime.reports()

    @app.get("/api/reports/{id}")
    async def report(id: str, request: Request):
        found = next((r for r in request.app.state.runtime.reports() if r["id"] == id), None)
        if found is None:
            raise HTTPException(404, "Report not found")
        return found

    @app.get("/api/incidents/{id}")
    async def incident(id: str, request: Request):
        if id not in request.app.state.runtime.incidents:
            raise HTTPException(404, "Incident not found")
        return request.app.state.runtime.incidents[id]

    @app.get("/api/logs")
    async def logs(request: Request, limit: int = 100, asset_id: str | None = None, level: str | None = None,
                   category: str | None = None, source_type: str | None = None):
        if not 1 <= limit <= 500:
            raise HTTPException(422, "limit must be 1..500")
        return [row for row in reversed(request.app.state.runtime.store.logs.values()) if (not asset_id or row["asset_id"] == asset_id)
                and (not level or row["level"] == level) and (not category or row.get("category") == category)
                and (not source_type or row.get("source_type") == source_type)][:limit]

    @app.get("/api/alerts")
    async def alerts(request: Request):
        runtime = request.app.state.runtime
        return list(runtime.alerts) + runtime.proactive.snapshot()

    @app.get("/api/proactive-alerts")
    async def proactive_alerts(request: Request):
        return request.app.state.runtime.proactive.snapshot()

    @app.get("/api/predictions")
    async def predictions(request: Request):
        return request.app.state.runtime.predictions

    @app.get("/api/statistics")
    async def statistics(request: Request):
        runtime = request.app.state.runtime
        return {"logs_buffered": len(runtime.store.logs), "incidents": sum(i["kind"] == "INCIDENT" for i in runtime.incidents.values()), "tasks": len(runtime.tasks),
                "proactive_alerts_active": sum(a["status"] == "ACTIVE" for a in runtime.proactive.snapshot()),
                "escalated": sum(i["status"] == "ESCALATED" for i in runtime.incidents.values()),
                "queues": {kind: queue.qsize() for kind, queue in runtime.queues.items()}}

    @app.get("/api/technicians")
    async def technicians(request: Request):
        return list(request.app.state.runtime.technicians.values())

    @app.put("/api/technicians/{id}")
    async def technician(id: str, body: Technician, request: Request):
        authorize(request)
        if body.id != id:
            raise HTTPException(422, "Technician ID mismatch")
        runtime = request.app.state.runtime
        async with runtime.lock:
            runtime.technicians[id] = body.model_dump(mode="json")
            result = await runtime.replan()
            if not result["passed"]:
                for item in runtime.incidents.values():
                    if item["status"] in {"AWAITING_APPROVAL", "SCHEDULED"}:
                        item.update(status="ESCALATED", failure_reasons=[result["reason"]])
                        for task in runtime.tasks.values():
                            if task["incident_id"] == item["id"] and task["status"] != "IN_PROGRESS" and task["status"] in {"PROPOSED", "SCHEDULED"}:
                                task["status"] = "ESCALATED"
                        runtime.event("incident.updated", item.copy())
                runtime.event("schedule.updated", list(runtime.tasks.values()))
        await runtime.persist()
        return {"technician": body.model_dump(mode="json"), "replan": result}

    @app.get("/api/tasks")
    async def tasks(request: Request):
        return list(request.app.state.runtime.tasks.values())

    @app.get("/api/schedule")
    async def schedule(request: Request):
        return {"tasks": list(request.app.state.runtime.tasks.values()), "approval_required": True}

    @app.post("/api/incidents/{id}/{action}")
    async def decide(id: str, action: str, body: Decision, request: Request):
        authorize(request)
        if action not in {"approve", "reject"}:
            raise HTTPException(404, "Unknown action")
        runtime = request.app.state.runtime
        try:
            result = await runtime.decision(id, action == "approve")
            result["supervisor_reason"] = body.reason
            await runtime.persist()
            return result
        except KeyError:
            raise HTTPException(404, "Incident not found") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/tasks/{id}/{action}")
    async def task_action(id: str, action: str, request: Request):
        authorize(request)
        runtime = request.app.state.runtime
        async with runtime.lock:
            task = runtime.tasks.get(id)
            if task is None:
                raise HTTPException(404, "Task not found")
            if action == "start" and task["status"] == "SCHEDULED":
                from datetime import datetime
                if now() < datetime.fromisoformat(task["start"]):
                    raise HTTPException(409, "Scheduled start time has not arrived")
                if any(runtime.tasks[d]["status"] != "COMPLETED" for d in task["dependencies"]):
                    raise HTTPException(409, "Dependencies are not complete")
                if any(t["status"] == "IN_PROGRESS" and (t["technician_id"] == task["technician_id"] or
                       (t["asset_id"] == task["asset_id"] and (t.get("work_area", "asset") == "asset" or task.get("work_area", "asset") == "asset" or t.get("work_area") == task.get("work_area")))) for t in runtime.tasks.values()):
                    raise HTTPException(409, "Resource already in use")
                if runtime.technicians[task["technician_id"]]["absent"]:
                    raise HTTPException(409, "Technician is absent")
                if any(runtime.inventory.get(part, 0) < quantity for part, quantity in task["parts"].items()):
                    raise HTTPException(409, "Parts unavailable")
                for part, quantity in task["parts"].items():
                    runtime.inventory[part] -= quantity
                task["parts_consumed"] = True
                task["status"] = "IN_PROGRESS"
                runtime.technicians[task["technician_id"]]["current_tasks"].append(id)
            elif action == "complete" and task["status"] in {"SCHEDULED", "IN_PROGRESS"}:
                if any(runtime.tasks[d]["status"] != "COMPLETED" for d in task["dependencies"]):
                    raise HTTPException(409, "Dependencies are not complete")
                if not task.get("parts_consumed"):
                    if any(runtime.inventory.get(part, 0) < quantity for part, quantity in task["parts"].items()):
                        raise HTTPException(409, "Parts unavailable")
                    for part, quantity in task["parts"].items():
                        runtime.inventory[part] -= quantity
                    task["parts_consumed"] = True
                task["status"] = "COMPLETED"
                task["completed_at"] = now().isoformat()
                current_tasks = runtime.technicians[task["technician_id"]]["current_tasks"]
                if id in current_tasks:
                    current_tasks.remove(id)
                related = [t for t in runtime.tasks.values() if t["incident_id"] == task["incident_id"] and t["status"] != "SUPERSEDED"]
                if all(t["status"] == "COMPLETED" for t in related):
                    runtime.incidents[task["incident_id"]]["status"] = "RESOLVED"
                    runtime.event("incident.updated", runtime.incidents[task["incident_id"]].copy())
            else:
                raise HTTPException(409, "Invalid task transition")
            runtime.event("schedule.updated", list(runtime.tasks.values()))
        await runtime.persist()
        return task

    @app.websocket("/ws")
    async def websocket(websocket: WebSocket):
        origin = websocket.headers.get("origin")
        if origin and origin not in settings.cors_origins:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        runtime = websocket.app.state.runtime
        queue = asyncio.Queue(maxsize=256)
        runtime.clients.add(queue)
        try:
            await websocket.send_json({"type": "snapshot", "data": runtime.snapshot()})
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                    await websocket.send_json(item)
                    if item["type"] == "resync.required":
                        break
                except asyncio.TimeoutError:
                    await websocket.send_json({"type": "heartbeat", "timestamp": now().isoformat()})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            runtime.clients.discard(queue)
    return app


app = create_app()
