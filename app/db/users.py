import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def upsert_user(
        telegram_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
) -> None:
    """Create the user if needed and refresh the username and name."""
    pool = await db.get_pool()

    await pool.execute(
        """
        INSERT INTO users (telegram_id, username, first_name)
        VALUES ($1, $2, $3)
        ON CONFLICT (telegram_id) DO UPDATE
        SET username = EXCLUDED.username,
            first_name = EXCLUDED.first_name;
        """,
        telegram_id,
        username,
        first_name,
    )

    log.debug("[DB] User upserted: telegram_id=%s", telegram_id)


async def ensure_owner(owner_id: int) -> None:
    """Store the owner from .env with role 'owner' (and demote a previous owner, if OWNER was changed)."""
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE users SET role = 'user' WHERE role = 'owner' AND telegram_id <> $1;",
                owner_id,
            )
            await conn.execute(
                """
                INSERT INTO users (telegram_id, role)
                VALUES ($1, 'owner')
                ON CONFLICT (telegram_id) DO UPDATE SET role = 'owner';
                """,
                owner_id,
            )

    log.info("[DB] Owner ensured: telegram_id=%s", owner_id)


async def get_user(telegram_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        "SELECT telegram_id, username, first_name, role FROM users WHERE telegram_id = $1;",
        telegram_id,
    )
    return dict(row) if row else None


async def set_auto(telegram_id: int, enabled: bool) -> None:
    """Automatic selection. Only posts published after it was turned on are sent."""
    pool = await db.get_pool()
    await pool.execute(
        "UPDATE users SET auto_since = CASE WHEN $2 THEN now() END WHERE telegram_id = $1;", telegram_id, enabled,
    )


async def is_auto(telegram_id: int) -> bool:
    pool = await db.get_pool()
    return bool(await pool.fetchval("SELECT auto_since IS NOT NULL FROM users WHERE telegram_id = $1;", telegram_id))


async def add_admin(telegram_id: int, added_by: int | None) -> bool:
    """:return: False if the user already is an admin."""
    pool = await db.get_pool()
    result = await pool.execute(
        "INSERT INTO admins (telegram_id, added_by) VALUES ($1, $2) ON CONFLICT DO NOTHING;", telegram_id, added_by,
    )
    return result == "INSERT 0 1"


async def remove_admin(telegram_id: int) -> bool:
    pool = await db.get_pool()
    return await pool.execute("DELETE FROM admins WHERE telegram_id = $1;", telegram_id) != "DELETE 0"


async def get_admins() -> list[dict]:
    pool = await db.get_pool()
    rows = await pool.fetch(
        """
        SELECT a.telegram_id, u.username, u.first_name FROM admins a
        LEFT JOIN users u ON u.telegram_id = a.telegram_id
        ORDER BY a.created_at;
        """
    )
    return [dict(row) for row in rows]


async def is_admin_in_db(telegram_id: int) -> bool:
    pool = await db.get_pool()
    return bool(await pool.fetchval("SELECT 1 FROM admins WHERE telegram_id = $1;", telegram_id))
