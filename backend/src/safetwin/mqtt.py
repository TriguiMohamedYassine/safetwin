"""Contract-gated gateway adapter. Never guess or rewrite existing wire formats."""
import asyncio
import json
import re
from typing import Literal
from pathlib import Path

import jsonschema
import paho.mqtt.client as mqtt
from pydantic import AwareDatetime

from safetwin.domain import ASSETS, Strict, Telemetry


class GatewayLog(Strict):
    id: str
    timestamp: AwareDatetime
    asset_id: str
    level: str
    message: str
    simulated: bool = False
    source_type: Literal["machine", "worker_badge"] = "machine"
    category: str = "machine_state"
    values: dict = {}


class Gateway:
    def __init__(self, settings, runtime):
        self.settings, self.runtime = settings, runtime
        self.client = None
        self.connected = False
        self.reason = "CONTRACTS_NOT_CONFIGURED"
        self.errors = 0
        self.inbound = asyncio.Queue(maxsize=1000)
        self.worker = None
        self.rules = {}

    def load_contracts(self):
        path = self.settings.contract_manifest
        if not path:
            return False
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != "1.2":
            raise ValueError("Gateway manifest must reference schema 1.2")
        root = self.settings.contracts_dir.resolve()
        for kind in ("telemetry", "logs", "prediction"):
            entry = manifest[kind]
            schema_path = (root / entry["schema"]).resolve()
            if not schema_path.is_relative_to(root):
                raise ValueError("Schema must stay inside shared_contracts")
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator.check_schema(schema)
            self.rules[kind] = (jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()), entry.get("fields", {}))
        return True

    async def start(self):
        if not self.settings.mqtt_host or not self.load_contracts():
            return
        loop = asyncio.get_running_loop()
        client = self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="safetwin-backend")
        if self.settings.mqtt_username:
            client.username_pw_set(self.settings.mqtt_username, self.settings.mqtt_password.get_secret_value() if self.settings.mqtt_password else None)
        def on_connect(client, userdata, flags, reason, properties):
            self.connected = reason == 0
            self.reason = "CONNECTED" if self.connected else "MQTT_CONNECT_REJECTED"
            if self.connected:
                client.subscribe([("safetwin/v1/+/telemetry", 1), ("safetwin/v1/+/logs", 1)])
        def on_message(client, userdata, message):
            if len(message.payload) > 65536:
                self.errors += 1
                return
            def enqueue():
                if self.inbound.full():
                    self.errors += 1
                else:
                    self.inbound.put_nowait((message.topic, message.payload))
            loop.call_soon_threadsafe(enqueue)
        client.on_connect = on_connect
        client.on_disconnect = lambda *args: setattr(self, "connected", False)
        client.on_message = on_message
        await asyncio.to_thread(client.connect, self.settings.mqtt_host, self.settings.mqtt_port)
        client.loop_start()
        self.worker = asyncio.create_task(self.consume())

    @staticmethod
    def extract(payload, mapping):
        result = {}
        for field, pointer in mapping.items():
            value = payload
            for component in pointer.split("."):
                value = value[component]
            result[field] = value
        return result

    async def consume(self):
        while True:
            topic, raw = await self.inbound.get()
            try:
                prefix, version, asset, kind = topic.split("/")
                if prefix != "safetwin" or version != "v1" or kind not in {"telemetry", "logs"}:
                    raise ValueError("Invalid topic")
                if kind == "telemetry" and asset not in ASSETS:
                    raise ValueError("Unsupported telemetry asset")
                if kind == "logs" and not re.fullmatch(r"(?:MOTOR|MACHINE|BADGE)_[0-9]{3}", asset):
                    raise ValueError("Unsupported log source")
                payload = json.loads(raw)
                validator, mapping = self.rules[kind]
                validator.validate(payload)
                values = self.extract(payload, mapping)
                if values.get("asset_id", asset) != asset:
                    raise ValueError("Topic/asset mismatch")
                values["asset_id"] = asset
                if kind == "telemetry":
                    prediction = await self.runtime.ingest_telemetry(Telemetry.model_validate(values))
                    if prediction:
                        outgoing = prediction.model_dump(mode="json")
                        self.rules["prediction"][0].validate(outgoing)
                        self.client.publish(f"safetwin/v1/{asset}/prediction", json.dumps(outgoing), qos=1)
                else:
                    values.setdefault("source_type", "worker_badge" if asset.startswith("BADGE_") else "machine")
                    log = GatewayLog.model_validate(values)
                    if log.level not in {"INFO", "WARN", "ERROR", "CRITICAL"}:
                        raise ValueError("Invalid log level")
                    await self.runtime.ingest_logs([log], raw=payload)
            except Exception:
                self.errors += 1
                self.reason = "INVALID_CONTRACT_MESSAGE"
            finally:
                self.inbound.task_done()

    async def close(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
        if self.client:
            self.client.disconnect()
            await asyncio.to_thread(self.client.loop_stop)
