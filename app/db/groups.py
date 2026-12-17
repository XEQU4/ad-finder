import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def link_group(owner_telegram_id: int, group_id: int, title: Optional[str]) -> None:
    """
    Make this group the user's filtering group. A user has one group, so the previous one is unlinked.
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "DELETE FROM telegram_groups WHERE owner_telegram_id = $1 AND group_id <> $2;",
                owner_telegram_id,
                group_id,
            )
            await conn.execute(
                """
                INSERT INTO telegram_groups (group_id, owner_telegram_id, title)
                VALUES ($1, $2, $3)
                ON CONFLICT (group_id) DO UPDATE
                SET owner_telegram_id = EXCLUDED.owner_telegram_id,
                    title = EXCLUDED.title;
                """,
                group_id,
                owner_telegram_id,
                title,
            )

    log.info("[DB] Group %s linked to user %s", group_id, owner_telegram_id)


async def get_user_group(owner_telegram_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        "SELECT group_id, title, owner_telegram_id FROM telegram_groups WHERE owner_telegram_id = $1;",
        owner_telegram_id,
    )
    return dict(row) if row else None


async def get_group(group_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        "SELECT group_id, title, owner_telegram_id FROM telegram_groups WHERE group_id = $1;",
        group_id,
    )
    return dict(row) if row else None


async def unlink_group(group_id: int) -> bool:
    pool = await db.get_pool()

    result = await pool.execute("DELETE FROM telegram_groups WHERE group_id = $1;", group_id)

    log.info("[DB] Group %s unlinked: %s", group_id, result != "DELETE 0")
    return result != "DELETE 0"


async def migrate_group(old_group_id: int, new_group_id: int) -> None:
    """A group became a supergroup and got a new ID."""
    pool = await db.get_pool()

    await pool.execute(
        "UPDATE telegram_groups SET group_id = $2 WHERE group_id = $1;",
        old_group_id,
        new_group_id,
    )

    log.info("[DB] Group migrated: %s -> %s", old_group_id, new_group_id)
