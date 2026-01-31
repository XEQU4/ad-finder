import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def upsert_group(
        chat_id: int,
        owner_user_id: int,
        title: Optional[str] = None,
) -> int:
    """
    Создать или обновить группу.
    Возвращает id группы.
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO groups (telegram_chat_id, owner_user_id, title)
            VALUES ($1, $2, $3)
            ON CONFLICT (telegram_chat_id) DO UPDATE
            SET
                owner_user_id = EXCLUDED.owner_user_id,
                title = EXCLUDED.title
            RETURNING id;
            """,
            chat_id,
            owner_user_id,
            title,
        )

    if not row:
        raise RuntimeError("Не удалось создать/обновить группу")

    return int(row["id"])


async def get_group_by_chat_id(chat_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, telegram_chat_id, owner_user_id, title
            FROM groups
            WHERE chat_id = $1;
            """,
            chat_id,
        )

    if not row:
        return None

    return dict(row)


async def get_groups() -> list[dict]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, telegram_chat_id, owner_user_id, title
            FROM groups;
            """
        )

    return [dict(r) for r in rows]


async def is_group_owner(chat_id: int, user_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM groups
            WHERE telegram_chat_id = $1 AND owner_user_id = $2
            """,
            chat_id,
            user_id,
        )

    return row is not None


async def delete_group(chat_id: int) -> None:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM groups
            WHERE telegram_chat_id = $1;
            """
        )

    return result != "DELETE 0"
