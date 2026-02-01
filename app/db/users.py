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
    log.debug(
        "[DB] Upsert user: telegram_id=%s, username=%s, first_name=%s",
        telegram_id,
        username,
        first_name,
    )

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
        log.error("[DB] Failed to upsert user: telegram_id=%s", telegram_id)
        raise RuntimeError("Failed to upsert user")

    log.info("[DB] User upserted: telegram_id=%s", telegram_id)

    return int(row["telegram_id"])


async def get_user_by_telegram_id(
        telegram_id: int
) -> Optional[dict]:
    """
    Используется для получения данных пользователя из базы данных
    по его телеграм id.
    Возвращает либо данные в виде словаря, либо None.
    """
    log.debug("[DB] Fetching user by telegram_id=%s", telegram_id)

    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT telegram_id, username, first_name, role
        FROM users
        WHERE telegram_id = $1;
        """,
        telegram_id,
    )

    if row:
        log.info("[DB] User found: telegram_id=%s", telegram_id)
        return dict(row)

    log.info("[DB] User not found: telegram_id=%s", telegram_id)
    return None


async def get_owner_id() -> list[int]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT telegram_id
        FROM users
        WHERE role = 'owner';
        """
    )

    owners = [int(r["telegram_id"]) for r in rows]

    log.info("[DB] Owners fetched: count=%s", len(owners))

    return owners


async def set_owner(telegram_id: int) -> None:
    log.info("[DB] Setting owner role: telegram_id=%s", telegram_id)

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
        log.error("[DB] Cannot set owner, user not found: telegram_id=%s", telegram_id)
        raise RuntimeError("User not found, cannot set owner")

    log.info("[DB] Owner role set: telegram_id=%s", telegram_id)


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

    is_owner_flag = row is not None

    log.debug(
        "[DB] Owner check: telegram_id=%s, is_owner=%s",
        telegram_id,
        is_owner_flag,
    )

    return is_owner_flag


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
