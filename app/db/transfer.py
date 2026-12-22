"""Wiping everything of the previous owner when the bot is handed over."""
import logging
from datetime import datetime

from app.db.pool import db

log = logging.getLogger(__name__)

# Payments stay: refunds that are not finished yet are taken from there
_WIPED = (
    "group_sent_ads, group_filters, telegram_groups, bot_groups, ad_tags, ad_media, advertisements, tags, categories, "
    "admins, users, settings"
)
_UPSERT_USER = "INSERT INTO users (telegram_id, username, first_name, role) VALUES ($1, $2, $3, $4);"


async def get_chats_and_ads() -> tuple[list[int], list[int]]:
    """:return: groups the bot is in, and posts that may have scheduled jobs."""
    pool = await db.get_pool()
    groups = await pool.fetch("SELECT group_id FROM telegram_groups UNION SELECT group_id FROM bot_groups;")
    ads = await pool.fetch("SELECT id FROM advertisements WHERE status <> 'expired';")
    return [row["group_id"] for row in groups], [row["id"] for row in ads]


async def count_before_transfer() -> dict:
    pool = await db.get_pool()
    return dict(await pool.fetchrow(
        """
        SELECT
            count(*) FILTER (WHERE a.status = 'active') AS active,
            count(*) FILTER (WHERE a.status = 'scheduled') AS waiting,
            count(*) FILTER (WHERE a.status = 'active' AND p.id IS NOT NULL) AS active_paid,
            count(*) FILTER (WHERE a.status = 'scheduled' AND p.id IS NOT NULL) AS waiting_paid
        FROM advertisements a LEFT JOIN payments p ON p.ad_id = a.id AND p.status = 'done';
        """
    ))


async def transfer_in_db(owner: tuple, support: tuple | None, settings: dict[str, str]) -> None:
    """
    All or nothing. Payments for posts that have not been published are marked for a refund.

    IDs of posts are not reused, so a job left from an old post can't publish a new one.

    :param owner: (Telegram ID, username, first name), support is the same
    """
    pool = await db.get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("LOCK TABLE advertisements, payments IN ACCESS EXCLUSIVE MODE;")
            await conn.execute(
                """
                UPDATE payments SET status = 'refunding'
                WHERE status = 'paid' OR (
                    status = 'done' AND ad_id IN (SELECT id FROM advertisements WHERE status = 'scheduled')
                );
                """
            )
            # Unpaid invoices stop working; if one is paid at this very moment, the Stars are returned
            await conn.execute("DELETE FROM payments WHERE status = 'pending';")
            await conn.execute(f"TRUNCATE {_WIPED};")
            await conn.execute(_UPSERT_USER, *owner, "owner")
            if support:
                await conn.execute(_UPSERT_USER, *support, "user")
                await conn.execute("INSERT INTO admins (telegram_id) VALUES ($1);", support[0])
            await conn.executemany("INSERT INTO settings (key, value) VALUES ($1, $2);", list(settings.items()))
    log.info(f"[DB] The bot is transferred to {owner[0]}, the previous data is wiped")


def dump_time(value: datetime) -> str:
    return value.isoformat(timespec="seconds")
