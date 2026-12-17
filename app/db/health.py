import asyncpg

from app.db.pool import db


async def check_connection() -> bool:
    """Simple DB health check: returns True if the connection is alive."""
    pool = await db.get_pool()

    try:
        async with pool.acquire() as conn:
            await conn.execute("SELECT 1;")
        return True
    except (asyncpg.PostgresError, ConnectionError, OSError):
        return False
