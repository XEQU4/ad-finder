"""Settings changed in the bot itself; they win over .env."""
from app.db.pool import db


async def get_setting(key: str) -> str | None:
    pool = await db.get_pool()
    return await pool.fetchval("SELECT value FROM settings WHERE key = $1;", key)


async def set_setting(key: str, value: str) -> None:
    pool = await db.get_pool()
    await pool.execute(
        "INSERT INTO settings (key, value) VALUES ($1, $2) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;",
        key,
        value,
    )
