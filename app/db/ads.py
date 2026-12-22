import logging
from datetime import datetime
from typing import Literal, Optional

from app.db.pool import db
from app.db.tags import get_or_create_tags

log = logging.getLogger(__name__)

MediaType = Literal["photo", "video"]


class TooManyWaitingPosts(Exception):
    """The user already has the most posts waiting for publication."""

_AD_SELECT = """
    SELECT
        a.id, a.owner_telegram_id, a.category_id, c.name AS category_name,
        a.description, a.price, a.status::text AS status,
        a.publish_at, a.expires_at, a.channel_id, a.channel_message_id, a.channel_message_ids, a.active_days, a.contact, a.created_at
    FROM advertisements a
    JOIN categories c ON c.id = a.category_id
"""


async def create_scheduled_ad(
        owner_telegram_id: int,
        category_id: int,
        description: str,
        price: int,
        publish_at: datetime,
        tag_ids: list[int],
        new_tag_names: list[str],
        media: list[tuple[MediaType, str]],
        active_days: int | None = None,
        contact: str | None = None,
        payment_id: int | None = None,
        max_waiting: int | None = None,
) -> int:
    """
    Save a post waiting for publication together with its media and tags, in one transaction.

    New tags are created only here, so tags of a cancelled draft don't pile up in the category.

    A paid post closes its payment in the same transaction, so it can be neither lost nor created twice.

    :param max_waiting: refuse if the user already has this many posts waiting for publication.
    :raises TooManyWaitingPosts:
    :return: ID of the post.
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            if max_waiting is not None:
                # The lock makes two posts created at once count each other
                await conn.execute("SELECT pg_advisory_xact_lock($1);", owner_telegram_id)
                waiting = await conn.fetchval(
                    "SELECT count(*) FROM advertisements WHERE owner_telegram_id = $1 AND status = 'scheduled';",
                    owner_telegram_id,
                )
                if waiting >= max_waiting:
                    raise TooManyWaitingPosts
            ad_id = await conn.fetchval(
                """
                INSERT INTO advertisements (owner_telegram_id, category_id, description, price, publish_at, active_days, contact)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                RETURNING id;
                """,
                owner_telegram_id,
                category_id,
                description,
                price,
                publish_at,
                active_days,
                contact,
            )

            if payment_id is not None:
                closed = await conn.execute(
                    "UPDATE payments SET status = 'done', ad_id = $2 WHERE id = $1 AND status = 'paid';",
                    payment_id,
                    ad_id,
                )
                if closed != "UPDATE 1":
                    raise RuntimeError(f"Payment {payment_id} is not waiting for a post")

            all_tag_ids = list(dict.fromkeys(
                tag_ids + await get_or_create_tags(conn, category_id, new_tag_names, owner_telegram_id)
            ))
            await conn.executemany(
                "INSERT INTO ad_tags (ad_id, tag_id) VALUES ($1, $2) ON CONFLICT DO NOTHING;",
                [(ad_id, tag_id) for tag_id in all_tag_ids],
            )

            await conn.executemany(
                "INSERT INTO ad_media (ad_id, position, file_id, media_type) VALUES ($1, $2, $3, $4);",
                [(ad_id, position, file_id, media_type) for position, (media_type, file_id) in enumerate(media)],
            )

    log.info("[DB] Scheduled ad created: ad_id=%s, owner=%s, publish_at=%s", ad_id, owner_telegram_id, publish_at)
    return int(ad_id)


async def get_ad(ad_id: int) -> Optional[dict]:
    """
    Post with its category name, tag names and media list:
        {..., "tags": ["красное", ...], "media": [("photo", file_id), ...]}
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(_AD_SELECT + " WHERE a.id = $1;", ad_id)
        if not row:
            return None

        tags = await conn.fetch(
            """
            SELECT t.name FROM ad_tags at
            JOIN tags t ON t.id = at.tag_id
            WHERE at.ad_id = $1
            ORDER BY t.name;
            """,
            ad_id,
        )
        media = await conn.fetch(
            "SELECT media_type, file_id FROM ad_media WHERE ad_id = $1 ORDER BY position;",
            ad_id,
        )

    ad = dict(row)
    ad["tags"] = [r["name"] for r in tags]
    ad["media"] = [(r["media_type"], r["file_id"]) for r in media]
    return ad


async def get_scheduled_ads(owner_telegram_id: int, offset: int = 0, limit: int = 5) -> list[dict]:
    """Posts of the user waiting for publication, soonest first."""
    pool = await db.get_pool()

    rows = await pool.fetch(
        _AD_SELECT + """
        WHERE a.owner_telegram_id = $1 AND a.status = 'scheduled'
        ORDER BY a.publish_at, a.id
        OFFSET $2 LIMIT $3;
        """,
        owner_telegram_id,
        offset,
        limit,
    )
    return [dict(r) for r in rows]


async def count_scheduled_ads(owner_telegram_id: int) -> int:
    pool = await db.get_pool()
    return await pool.fetchval(
        "SELECT count(*) FROM advertisements WHERE owner_telegram_id = $1 AND status = 'scheduled';",
        owner_telegram_id,
    )


async def reschedule_ad(ad_id: int, owner_telegram_id: int, publish_at: datetime) -> bool:
    pool = await db.get_pool()
    result = await pool.execute(
        """
        UPDATE advertisements SET publish_at = $3
        WHERE id = $1 AND owner_telegram_id = $2 AND status = 'scheduled';
        """,
        ad_id,
        owner_telegram_id,
        publish_at,
    )
    return result != "UPDATE 0"


async def count_user_ads(owner_telegram_id: int) -> int:
    pool = await db.get_pool()
    return await pool.fetchval(
        "SELECT count(*) FROM advertisements WHERE owner_telegram_id = $1 AND status = 'active';", owner_telegram_id,
    )


async def get_user_ads(owner_telegram_id: int, limit: int = 10, offset: int = 0) -> list[dict]:
    """Published posts of the user that are still shown in selections, newest first."""
    pool = await db.get_pool()

    rows = await pool.fetch(
        _AD_SELECT + """
        WHERE a.owner_telegram_id = $1 AND a.status = 'active'
        ORDER BY a.publish_at DESC, a.id DESC
        LIMIT $2 OFFSET $3;
        """,
        owner_telegram_id,
        limit,
        offset,
    )
    return [dict(r) for r in rows]


async def get_ads_by_status(status: str) -> list[dict]:
    pool = await db.get_pool()

    rows = await pool.fetch(_AD_SELECT + " WHERE a.status = $1::ad_status;", status)
    return [dict(r) for r in rows]


async def cancel_scheduled_ad(ad_id: int, owner_telegram_id: int) -> bool:
    """Delete a post that is still waiting for publication. A payment for it is marked for a refund."""
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            result = await conn.execute(
                "DELETE FROM advertisements WHERE id = $1 AND owner_telegram_id = $2 AND status = 'scheduled';",
                ad_id,
                owner_telegram_id,
            )
            if result != "DELETE 0":
                await conn.execute(
                    "UPDATE payments SET status = 'refunding' WHERE ad_id = $1 AND status = 'done';", ad_id,
                )

    log.info("[DB] Scheduled ad cancelled: ad_id=%s, success=%s", ad_id, result != "DELETE 0")
    return result != "DELETE 0"


async def mark_published(ad_id: int, channel_id: int, channel_message_ids: list[int], expires_at: datetime) -> bool:
    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE advertisements
        SET status = 'active', channel_message_id = $2, channel_message_ids = $4, expires_at = $3,
            channel_id = $5, publish_at = now()
        WHERE id = $1 AND status = 'scheduled';
        """,
        ad_id,
        channel_message_ids[0],
        expires_at,
        channel_message_ids,
        channel_id,
    )
    return result != "UPDATE 0"


async def mark_expired(ad_id: int, owner_telegram_id: int | None = None) -> bool:
    """
    Stop showing an active post in filtering.

    :param owner_telegram_id: when given, only the owner's post is changed.
    """
    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE advertisements
        SET status = 'expired', expires_at = LEAST(expires_at, now())
        WHERE id = $1 AND status = 'active' AND ($2::bigint IS NULL OR owner_telegram_id = $2);
        """,
        ad_id,
        owner_telegram_id,
    )
    return result != "UPDATE 0"


async def find_ads_for_group(
        group_id: int,
        category_id: int,
        tag_ids: list[int],
        min_price: int | None,
        max_price: int | None,
        limit: int,
) -> list[int]:
    """
    IDs of active posts of the category that have ALL the chosen tags, fit the price range
    and were not sent to this group before. Newest first.
    """
    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT a.id
        FROM advertisements a
        WHERE a.status = 'active'
          AND a.expires_at > now()
          AND a.category_id = $2
          AND ($4::bigint IS NULL OR a.price >= $4)
          AND ($5::bigint IS NULL OR a.price <= $5)
          AND (
                SELECT count(*) FROM ad_tags at
                WHERE at.ad_id = a.id AND at.tag_id = ANY($3::int[])
              ) = cardinality($3::int[])
          AND NOT EXISTS (
                SELECT 1 FROM group_sent_ads s
                WHERE s.group_id = $1 AND s.ad_id = a.id
              )
        ORDER BY a.publish_at DESC
        LIMIT $6;
        """,
        group_id,
        category_id,
        tag_ids,
        min_price,
        max_price,
        limit,
    )
    return [r["id"] for r in rows]


async def mark_sent(group_id: int, ad_id: int) -> None:
    pool = await db.get_pool()

    await pool.execute(
        "INSERT INTO group_sent_ads (group_id, ad_id) VALUES ($1, $2) ON CONFLICT DO NOTHING;",
        group_id,
        ad_id,
    )
