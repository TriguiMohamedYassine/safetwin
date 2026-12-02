"""Local demo launcher: run the backend on SQLite without editing backend/.env.

Loads backend/.env into this process (skipping SAFETWIN_DATABASE_URL), then starts
the API from a folder that has no .env so the PostgreSQL URL is not picked up.
"""
import os, sys
from pathlib import Path

backend = Path(__file__).resolve().parent / "backend"
for line in (backend / ".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    key = key.strip()
    if key == "SAFETWIN_DATABASE_URL":
        continue
    os.environ.setdefault(key, value.strip())

state_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "safetwin"
state_dir.mkdir(parents=True, exist_ok=True)
os.environ["SAFETWIN_DEMO_LOGS_ENABLED"] = "true"
os.environ["SAFETWIN_MODEL_DIR"] = str(backend / "artifacts")
os.environ["SAFETWIN_STATE_FILE"] = str(state_dir / "safetwin.sqlite3")
os.chdir(state_dir)

from safetwin.serve import main
main()
