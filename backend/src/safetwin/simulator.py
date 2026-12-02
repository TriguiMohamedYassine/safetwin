"""Send one fake raw log every 1 second and machine telemetry every second."""
import argparse
import json
import logging
import time
import random
from datetime import datetime, timezone, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from safetwin.monitor import ASSETS
from safetwin.domain import WORKERS


def make_batch(tick: int) -> dict:
    samples = [
        ("INFO", "Motor running normally; operating cycle completed"),
        ("INFO", "Sensor heartbeat received; readings stable"),
        ("WARN", "Simulated vibration warning; inspection recommended"),
        ("ERROR", "Simulated drive fault; maintenance required"),
        ("CRITICAL", "Simulated safety interlock activated"),
    ]
    logs = []
    for index, asset in enumerate(ASSETS):
        # Mostly normal logs; periodic faults exercise severity filters.
        level, message = samples[3] if index == 1 and tick % 180 >= 75 else samples[4] if index == 2 and tick % 180 >= 100 else samples[0]
        logs.append({"id": str(uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(),
                     "asset_id": asset, "level": level, "message": message, "simulated": True})
    return {"logs": logs}


def make_telemetry(asset, tick, timestamp=None):
    # Motor 1 develops non-safety model drift; motor 2 first drifts below every
    # safety limit (early-warning window for the LSTM), then crosses a safety limit.
    phase = tick % 180
    drift = asset == ASSETS[0] and phase >= 65
    danger = asset == ASSETS[1] and phase >= 80
    precursor = asset == ASSETS[1] and 65 <= phase < 80
    temperature = (85 if danger else 62 if drift else 58 if precursor else 45) + random.gauss(0, .8)
    ambient = 24 + random.gauss(0, .2)
    return {"id": str(uuid4()), "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
            "asset_id": asset, "temperature": temperature,
            "vibration_rms": (1.8 if drift else 1.4 if precursor else 1) + random.gauss(0, .03),
            "vibration_peak": (2.9 if drift else 1.8) + random.gauss(0, .06),
            "current": (3.4 if danger else 2.3 if precursor else 1.4) + random.gauss(0, .03), "voltage": 12 + random.gauss(0, .05),
            "ambient_temperature": ambient, "humidity": 45 + random.gauss(0, .6), "delta_t": temperature-ambient}


def make_events(tick, telemetry):
    logs = []
    def add(asset, source, category, level, message, values):
        logs.append({"id": str(uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(), "asset_id": asset,
                     "source_type": source, "category": category, "level": level, "message": message,
                     "values": values, "simulated": True})
    for sample in telemetry:
        asset = sample["asset_id"]
        temperature = round(sample["temperature"], 1)
        current = round(sample["current"], 2)
        add(asset, "machine", "temperature", "CRITICAL" if temperature > 80 else "INFO",
            f"Temperature {temperature} C; ambient {sample['ambient_temperature']:.1f} C", {"temperature_c": temperature, "ambient_c": round(sample["ambient_temperature"], 1)})
        add(asset, "machine", "vibration", "WARN" if sample["vibration_rms"] > 3 else "INFO",
            f"Vibration RMS {sample['vibration_rms']:.2f} mm/s; peak {sample['vibration_peak']:.2f} mm/s",
            {"vibration_rms": round(sample["vibration_rms"], 2), "vibration_peak": round(sample["vibration_peak"], 2)})
        add(asset, "machine", "electrical", "CRITICAL" if current > 3 else "INFO",
            f"Current {current} A; voltage {sample['voltage']:.2f} V", {"current_a": current, "voltage_v": round(sample["voltage"], 2)})
    for index, name in enumerate(WORKERS):
        asset = f"BADGE_{index+1:03d}"
        phase = tick % 180
        fall = index == 1 and 140 <= phase < 145
        battery = max(10, 96-index*9-tick//120)
        # Zone N is the area around MOTOR_00N; two workers per zone.
        details = {"worker_name": name, "zone": f"Workshop zone {index % 3 + 1}"}
        add(asset, "worker_badge", "presence", "INFO", f"{name} present in {details['zone']}", {**details, "present": True})
        add(asset, "worker_badge", "fall" if fall else "motion", "CRITICAL" if fall else "INFO",
            f"{name}: possible fall signal — supervisor verification required" if fall else f"{name}: {'walking' if tick%6 < 3 else 'stationary'}",
            {**details, "motion": "possible_fall" if fall else "walking" if tick%6 < 3 else "stationary"})
        add(asset, "worker_badge", "battery", "WARN" if battery < 20 else "INFO", f"{name} badge battery {battery}%", {**details, "battery_percent": battery})
    return {"logs": logs}


def raw_log_request(tick, phase, telemetry):
    """One global log per second. Two of every three seconds carry a machine log
    (state, temperature, vibration, electrical) and the third a worker-badge log, so
    each machine's recent history stays dense enough for incident log windows."""
    events = make_events(phase, telemetry)["logs"]
    machine = [("/api/demo/logs", log) for log in make_batch(phase)["logs"]]
    machine += [("/api/demo/events", log) for log in events if log["source_type"] == "machine"]
    badge = [("/api/demo/events", log) for log in events if log["source_type"] == "worker_badge"]
    # Interleave workers (all presence, then all motion, then all battery) so every badge reports every 18 s.
    order = {"presence": 0, "motion": 1, "fall": 1, "battery": 2}
    badge.sort(key=lambda item: order[item[1]["category"]])
    cycle, slot = divmod(tick, 3)
    if slot == 2:
        endpoint, log = badge[cycle % len(badge)]
    else:
        endpoint, log = machine[(2 * cycle + slot) % len(machine)]
    return endpoint, {"logs": [log]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--ticks", type=int, default=0, help="Stop after N sends; 0 runs continuously")
    parser.add_argument("--warmup", action="store_true", help="Replay 60 historical normal samples, then send live at 1 Hz")
    parser.add_argument("--recording", action="store_true", help="Video demo: model drift after 10 seconds, one machine safety incident after 30 seconds; implies warmup")
    parser.add_argument("--start-delay", type=int, default=0, help="Seconds to wait before beginning the scenario")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    tick = 0
    deadline = time.monotonic()
    def send(path, payload):
        request = Request(args.url.rstrip("/") + path, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=2) as response:
            return json.loads(response.read())
    if args.start_delay > 0:
        logging.info("Recording preparation: starting in %s seconds", args.start_delay)
        time.sleep(args.start_delay)
    if args.warmup or args.recording:
        end = datetime.now(timezone.utc).replace(microsecond=0)
        for second in range(60, 0, -1):
            for asset in ASSETS:
                send("/api/demo/telemetry", make_telemetry(asset, 0, end - timedelta(seconds=second)))
        logging.info("Historical normal replay completed (60 seconds); starting live 1 Hz")
        deadline = time.monotonic()
    while not args.ticks or tick < args.ticks:
        try:
            # Reuse existing payload generators without changing message formats.
            # Hold the final phase so the video has one stable maintenance mission.
            phase = (0 if tick < 10 else 65 if tick < 30 else 80) if args.recording else tick
            telemetry = [make_telemetry(asset, phase) for asset in ASSETS]
            for sample in telemetry:
                send("/api/demo/telemetry", sample)
            raw = raw_log_request(tick, phase, telemetry)
            if raw:
                result = send(*raw)
                logging.info("Sent tick %s: raw_logs=%s, telemetry=3", tick, result["accepted"])
            else:
                logging.info("Sent tick %s: telemetry=3 (one raw log every 1 second)", tick)
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            logging.warning("Send failed: %s", error)
        tick += 1
        deadline += 1.0
        # Avoid sending a burst to catch up after a long interruption.
        if deadline < time.monotonic():
            deadline = time.monotonic()
        time.sleep(max(0, deadline - time.monotonic()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
