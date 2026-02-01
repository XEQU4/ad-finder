import logging

from app.db.pool import db

log = logging.getLogger(__name__)


async def user_exists(telegram_id: int) -> bool:
    log.debug("[DB] Check user exists: telegram_id=%s", telegram_id)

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

    exists = row is not None

    log.debug(
        "[DB] User exists result: telegram_id=%s, exists=%s",
        telegram_id,
        exists,
    )

    return exists


async def group_exists(group_id: int) -> bool:
    log.debug("[DB] Check group exists: group_id=%s", group_id)

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT 1
            FROM telegram_groups
            WHERE id = $1;
            """,
            group_id,
        )

    exists = row is not None

    log.debug(
        "[DB] Group exists result: group_id=%s, exists=%s",
        group_id,
        exists,
    )

    return exists


async def category_exists(category_id: int) -> bool:
    log.debug("[DB] Check category exists: category_id=%s", category_id)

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

    exists = row is not None

    log.debug(
        "[DB] Category exists result: category_id=%s, exists=%s",
        category_id,
        exists,
    )

    return exists
