"""Groups of users, where selections of posts are sent, and every group the bot is in."""
import logging

from app.db.pool import db

log = logging.getLogger(__name__)

_GROUP_SELECT = "SELECT group_id, title, owner_telegram_id, is_enabled, created_at FROM telegram_groups"


async def link_group(owner_telegram_id: int, group_id: int, title: str | None) -> int | None:
    """
    Add the group to the user's groups (enabled).

    :return: ID of the user the group belonged to before, if it was someone else.
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            previous = await conn.fetchval(
                "SELECT owner_telegram_id FROM telegram_groups WHERE group_id = $1 FOR UPDATE;", group_id,
            )
            await conn.execute(
                """
                INSERT INTO telegram_groups (group_id, owner_telegram_id, title)
                VALUES ($1, $2, $3)
                ON CONFLICT (group_id) DO UPDATE
                SET owner_telegram_id = EXCLUDED.owner_telegram_id,
                    title = COALESCE(EXCLUDED.title, telegram_groups.title),
                    is_enabled = telegram_groups.is_enabled OR telegram_groups.owner_telegram_id <> EXCLUDED.owner_telegram_id;
                """,
                group_id,
                owner_telegram_id,
                title,
            )
            if previous is not None and previous != owner_telegram_id:
                # The previous user's own filter for this group is not theirs to keep
                await conn.execute(
                    "DELETE FROM group_filters WHERE group_id = $1 AND owner_telegram_id <> $2;",
                    group_id,
                    owner_telegram_id,
                )

    log.info("[DB] Group %s linked to user %s", group_id, owner_telegram_id)
    return previous if previous != owner_telegram_id else None


async def get_user_groups(owner_telegram_id: int) -> list[dict]:
    pool = await db.get_pool()
    rows = await pool.fetch(
        _GROUP_SELECT + " WHERE owner_telegram_id = $1 ORDER BY lower(coalesce(title, '')), group_id;",
        owner_telegram_id,
    )
    return [dict(row) for row in rows]


async def get_group(group_id: int) -> dict | None:
    pool = await db.get_pool()
    row = await pool.fetchrow(_GROUP_SELECT + " WHERE group_id = $1;", group_id)
    return dict(row) if row else None


async def set_group_enabled(group_id: int, owner_telegram_id: int, enabled: bool) -> bool:
    pool = await db.get_pool()
    result = await pool.execute(
        "UPDATE telegram_groups SET is_enabled = $3 WHERE group_id = $1 AND owner_telegram_id = $2;",
        group_id,
        owner_telegram_id,
        enabled,
    )
    return result != "UPDATE 0"


async def set_group_title(group_id: int, title: str) -> None:
    pool = await db.get_pool()
    await pool.execute("UPDATE telegram_groups SET title = $2 WHERE group_id = $1;", group_id, title)
    await pool.execute("UPDATE bot_groups SET title = $2 WHERE group_id = $1;", group_id, title)


async def unlink_group(group_id: int, owner_telegram_id: int | None = None) -> bool:
    """:param owner_telegram_id: when given, only this user's group is unlinked."""
    pool = await db.get_pool()
    result = await pool.execute(
        "DELETE FROM telegram_groups WHERE group_id = $1 AND ($2::bigint IS NULL OR owner_telegram_id = $2);",
        group_id,
        owner_telegram_id,
    )
    log.info("[DB] Group %s unlinked: %s", group_id, result != "DELETE 0")
    return result != "DELETE 0"


async def migrate_group(old_group_id: int, new_group_id: int) -> None:
    """A group became a supergroup and got a new ID."""
    pool = await db.get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("UPDATE telegram_groups SET group_id = $2 WHERE group_id = $1;", old_group_id, new_group_id)
            # The new ID may already be remembered (from a message in the new supergroup): keep one row
            await conn.execute("DELETE FROM bot_groups WHERE group_id = $1;", new_group_id)
            await conn.execute("UPDATE bot_groups SET group_id = $2 WHERE group_id = $1;", old_group_id, new_group_id)
    log.info("[DB] Group migrated: %s -> %s", old_group_id, new_group_id)


async def remember_bot_group(group_id: int, title: str | None, added_by: int | None) -> None:
    pool = await db.get_pool()
    await pool.execute(
        """
        INSERT INTO bot_groups (group_id, title, added_by) VALUES ($1, $2, $3)
        ON CONFLICT (group_id) DO UPDATE
        SET title = COALESCE(EXCLUDED.title, bot_groups.title),
            added_by = COALESCE(EXCLUDED.added_by, bot_groups.added_by),
            updated_at = now();
        """,
        group_id,
        title,
        added_by,
    )


async def forget_bot_group(group_id: int) -> None:
    pool = await db.get_pool()
    await pool.execute("DELETE FROM bot_groups WHERE group_id = $1;", group_id)


async def get_unlinked_bot_groups() -> list[dict]:
    """Groups the bot is in that nobody has linked yet."""
    pool = await db.get_pool()
    rows = await pool.fetch(
        """
        SELECT b.group_id, b.title FROM bot_groups b
        WHERE NOT EXISTS (SELECT 1 FROM telegram_groups g WHERE g.group_id = b.group_id)
        ORDER BY b.updated_at DESC
        LIMIT 200;
        """
    )
    return [dict(row) for row in rows]
