from safetwin.simulator import make_telemetry, raw_log_request
from safetwin.domain import ASSETS, BADGES
from safetwin.monitor import DemoBatch, DemoEvents


def test_exactly_one_log_every_second_across_all_sources():
    telemetry = [make_telemetry(asset, 0) for asset in ASSETS]
    emitted = []
    cycle = 3 * 3 * len(BADGES)  # badge logs use every third second
    for tick in range(cycle):
        request = raw_log_request(tick, 0, telemetry)
        endpoint, payload = request
        batch = (DemoBatch if endpoint == '/api/demo/logs' else DemoEvents).model_validate(payload)
        assert len(batch.logs) == 1
        emitted.append(batch.logs[0])
    assert len(emitted) == cycle
    assert {log.asset_id for log in emitted} == set(ASSETS + BADGES)
    assert len(BADGES) == 6
    machine_share = sum(log.asset_id in ASSETS for log in emitted) / len(emitted)
    assert abs(machine_share - 2 / 3) < 0.01


def test_every_worker_badge_reports_well_within_the_30_second_stale_limit():
    telemetry = [make_telemetry(asset, 0) for asset in ASSETS]
    last, gaps = {}, {}
    for tick in range(200):
        _, payload = raw_log_request(tick, 0, telemetry)
        asset = payload["logs"][0]["asset_id"]
        if asset in BADGES:
            if asset in last:
                gaps[asset] = max(gaps.get(asset, 0), tick - last[asset])
            last[asset] = tick
    assert set(gaps) == set(BADGES) and max(gaps.values()) <= 20
