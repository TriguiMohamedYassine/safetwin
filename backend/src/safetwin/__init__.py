"""SafeTwin backend."""
import asyncio
import sys

# psycopg's async libpq sockets require a Selector loop on Windows.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
