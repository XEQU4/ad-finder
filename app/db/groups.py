import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def upsert_group(
        chat_id: int,
        owner_telegram_id: int,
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
            INSERT INTO telegram_groups (group_id, owner_telegram_id, title)
            VALUES ($1, $2, $3)
            ON CONFLICT (group_id) DO UPDATE
            SET
                owner_telegram_id = EXCLUDED.owner_telegram_id,
                title = EXCLUDED.title
            RETURNING id;
            """,
            chat_id,
            owner_telegram_id,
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
            SELECT id, group_id, owner_telegram_id, title
            FROM telegram_groups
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
            SELECT id, group_id, owner_telegram_id, title
            FROM telegram_groups;
            """
        )

    return [dict(r) for r in rows]


async def is_group_owner(chat_id: int, telegram_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM telegram_groups
            WHERE group_id = $1 AND owner_telegram_id = $2
            """,
            chat_id,
            telegram_id,
        )

    return row is not None


async def delete_group(chat_id: int) -> None:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM telegram_groups
            WHERE group_id = $1;
            """,
            chat_id,
        )

    return result != "DELETE 0"
