import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def upsert_user(
        telegram_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
) -> int:
    """
    Create user if not exists or update basic info.
    Returns internal user id.
    """
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO users (telegram_id, username, first_name)
        VALUES ($1, $2, $3)
        ON CONFLICT (telegram_id) DO UPDATE
        SET
            username = EXCLUDED.username,
            first_name = EXCLUDED.first_name
        RETURNING id;
        """,
        telegram_id,
        username,
        first_name,
    )

    if not row:
        raise RuntimeError("Failed to upsert user")

    return int(row["id"])


async def get_user_by_telegram_id(telegram_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT id, telegram_id, username, first_name, role
        FROM users
        WHERE telegram_id = $1;
        """,
        telegram_id,
    )

    return dict(row) if row else None


async def get_owner_id() -> list[int]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT telegram_id
        FROM users
        WHERE role = 'owner';
        """
    )

    return [int(r["telegram_id"]) for r in rows]


async def set_owner(telegram_id: int) -> None:
    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE users
        SET role = 'owner'
        WHERE telegram_id = $1;
        """,
        telegram_id,
    )

    if result == "UPDATE 0":
        raise RuntimeError("User not found, cannot set owner")


async def is_owner(telegram_id: int) -> bool:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT 1
        FROM users
        WHERE telegram_id = $1 AND role = 'owner';
        """,
        telegram_id,
    )

    return row is not None


# Любой /start:
# await upsert_user(
#     telegram_id=message.from_user.id,
#     username=message.from_user.username,
#     first_name=message.from_user.first_name,
# )
#
# await upsert_user(123, "test", "User")
# await set_admin(123)
# assert await is_admin(123) is True
