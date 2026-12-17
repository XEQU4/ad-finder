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
