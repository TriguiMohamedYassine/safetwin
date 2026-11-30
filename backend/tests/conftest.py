import pytest


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("SAFETWIN_STATE_FILE", str(tmp_path / "state.sqlite3"))
    monkeypatch.setenv("SAFETWIN_MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("SAFETWIN_AGENT_MODE", "demo")
