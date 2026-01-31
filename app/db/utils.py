import logging

from app.db.pool import db

log = logging.getLogger(__name__)


async def user_exists(telegram_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM users
            WHERE telegram_id = $1;
            """,
            telegram_id,
        )

    return row is not None


async def group_exists(group_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM groups
            WHERE id = $1;
            """,
            group_id,
        )

    return row is not None


async def category_exists(category_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM categories
            WHERE id = $1
              AND is_active = TRUE;
            """,
            category_id,
        )

    return row is not None


async def is_group_owner(group_id: int, user_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM groups
            WHERE id = $1 AND owner_user_id = $2;
            """,
            group_id,
            user_id,
        )

    return row is not None
