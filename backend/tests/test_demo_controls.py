import time
from fastapi.testclient import TestClient
from safetwin.config import Settings
from safetwin.main import create_app


def test_start_idempotent_reset_clears_and_stops(tmp_path):
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True)
    app = create_app(settings)
    with TestClient(app) as client:
        initial = client.get('/api/monitor').json()
        assert initial['demo']['status'] == 'IDLE'
        assert client.post('/api/demo/start').status_code == 200
        first_task = app.state.demo.task
        assert client.post('/api/demo/start').status_code == 200
        assert app.state.demo.task is first_task
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not client.get('/api/monitor').json()['logs']:
            time.sleep(.05)
        assert client.get('/api/monitor').json()['logs']
        assert client.post('/api/demo/reset').status_code == 200
        for _ in range(2):
            result = client.get('/api/monitor').json()
            assert result['demo']['status'] == 'IDLE'
            assert result['demo']['generation'] != initial['demo']['generation']
            assert not any(result[key] for key in ['logs', 'detections', 'tasks', 'agent_steps', 'proactive_alerts', 'predictions', 'badges'])
        assert app.state.runtime.repository.sqlite.execute('SELECT payload FROM safetwin_state WHERE id=1').fetchone()[0] == '{}'
        assert client.post('/api/demo/start').status_code == 200


def test_demo_controls_require_demo_mode_and_authorization():
    with TestClient(create_app(Settings(_env_file=None, database_url=None, demo_logs_enabled=False))) as client:
        assert client.post('/api/demo/start').status_code == 404
        assert client.post('/api/demo/reset').status_code == 404
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True, supervisor_token='test-token')
    with TestClient(create_app(settings)) as client:
        assert client.post('/api/demo/start').status_code == 403
        assert client.post('/api/demo/reset').status_code == 403
        assert client.post('/api/demo/reset', headers={'Authorization':'Bearer test-token'}).status_code == 200
