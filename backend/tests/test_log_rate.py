from safetwin.simulator import make_telemetry, raw_log_request
from safetwin.domain import ASSETS
from safetwin.monitor import DemoBatch, DemoEvents


def test_exactly_one_log_every_second_across_all_sources():
    telemetry = [make_telemetry(asset, 0) for asset in ASSETS]
    emitted = []
    for tick in range(21):
        request = raw_log_request(tick, 0, telemetry)
        endpoint, payload = request
        batch = (DemoBatch if endpoint == '/api/demo/logs' else DemoEvents).model_validate(payload)
        assert len(batch.logs) == 1
        emitted.append(batch.logs[0])
    assert len(emitted) == 21
    assert {log.asset_id for log in emitted} == set(ASSETS + ['BADGE_001', 'BADGE_002', 'BADGE_003'])
