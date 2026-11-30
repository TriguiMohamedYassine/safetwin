import asyncio
import json
import sqlite3

from psycopg_pool import AsyncConnectionPool


class Repository:
    """Transactional snapshots. PostgreSQL in deployment, SQLite for local demo."""
    def __init__(self, settings):
        self.settings = settings
        self.pool = None
        self.sqlite = None
        self.lock = asyncio.Lock()

    async def open(self):
        if self.settings.database_url:
            self.pool = AsyncConnectionPool(self.settings.database_url.get_secret_value(), open=False, timeout=5)
            await self.pool.open(wait=True)
            async with self.pool.connection() as conn:
                await conn.execute("CREATE TABLE IF NOT EXISTS safetwin_state (id integer PRIMARY KEY, payload jsonb NOT NULL)")
        else:
            self.settings.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.sqlite = sqlite3.connect(self.settings.state_file, check_same_thread=False)
            self.sqlite.execute("PRAGMA journal_mode=WAL")
            self.sqlite.execute("CREATE TABLE IF NOT EXISTS safetwin_state (id integer PRIMARY KEY, payload text NOT NULL)")
            self.sqlite.commit()

    async def load(self):
        if self.pool:
            async with self.pool.connection() as conn:
                result = await (await conn.execute("SELECT payload FROM safetwin_state WHERE id=1")).fetchone()
                return result[0] if result else None
        result = self.sqlite.execute("SELECT payload FROM safetwin_state WHERE id=1").fetchone()
        return json.loads(result[0]) if result else None

    async def save(self, payload):
        encoded = json.dumps(payload, allow_nan=False)
        async with self.lock:
            if self.pool:
                async with self.pool.connection() as conn:
                    await conn.execute("INSERT INTO safetwin_state VALUES (1, %s::jsonb) ON CONFLICT (id) DO UPDATE SET payload=excluded.payload", (encoded,))
            else:
                def write():
                    with self.sqlite:
                        self.sqlite.execute("INSERT INTO safetwin_state VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload", (encoded,))
                await asyncio.to_thread(write)

    async def close(self):
        if self.pool:
            await self.pool.close()
        if self.sqlite:
            self.sqlite.close()
