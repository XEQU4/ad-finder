"""
Filters of selections. group_id None is the user's common filter, otherwise the group's own one.
A group without its own filter uses the common one.
"""
from app.db.pool import db

_FILTER_SELECT = """
    SELECT f.id, f.owner_telegram_id, f.group_id, f.category_id, c.name AS category_name, f.tag_ids,
           ARRAY(SELECT t.name FROM tags t WHERE t.id = ANY(f.tag_ids) ORDER BY t.name) AS tags,
           f.min_price, f.max_price
    FROM group_filters f
    JOIN categories c ON c.id = f.category_id
"""


async def get_filter(owner_telegram_id: int, group_id: int | None) -> dict | None:
    """The filter itself, without falling back to the common one."""
    pool = await db.get_pool()
    row = await pool.fetchrow(
        _FILTER_SELECT + " WHERE f.owner_telegram_id = $1 AND f.group_id IS NOT DISTINCT FROM $2;",
        owner_telegram_id,
        group_id,
    )
    return dict(row) if row else None


async def get_effective_filter(owner_telegram_id: int, group_id: int) -> dict | None:
    """The group's own filter, or the common one."""
    return await get_filter(owner_telegram_id, group_id) or await get_filter(owner_telegram_id, None)


async def get_own_filter_group_ids(owner_telegram_id: int) -> set[int]:
    pool = await db.get_pool()
    rows = await pool.fetch(
        "SELECT group_id FROM group_filters WHERE owner_telegram_id = $1 AND group_id IS NOT NULL;",
        owner_telegram_id,
    )
    return {row["group_id"] for row in rows}


async def save_filter(
        owner_telegram_id: int,
        group_id: int | None,
        category_id: int,
        tag_ids: list[int],
        min_price: int | None,
        max_price: int | None,
) -> None:
    pool = await db.get_pool()
    await pool.execute(
        """
        INSERT INTO group_filters (owner_telegram_id, group_id, category_id, tag_ids, min_price, max_price)
        VALUES ($1, $2, $3, $4::int[], $5, $6)
        ON CONFLICT (owner_telegram_id, group_id) DO UPDATE
        SET category_id = EXCLUDED.category_id, tag_ids = EXCLUDED.tag_ids,
            min_price = EXCLUDED.min_price, max_price = EXCLUDED.max_price;
        """,
        owner_telegram_id,
        group_id,
        category_id,
        tag_ids,
        min_price,
        max_price,
    )


async def delete_filter(owner_telegram_id: int, group_id: int | None) -> bool:
    pool = await db.get_pool()
    result = await pool.execute(
        "DELETE FROM group_filters WHERE owner_telegram_id = $1 AND group_id IS NOT DISTINCT FROM $2;",
        owner_telegram_id,
        group_id,
    )
    return result != "DELETE 0"


async def find_groups_for_ad(ad_id: int) -> list[dict]:
    """
    Groups that should get this active post automatically: the group's owner has automatic selection on
    (and turned it on before the post was published), the group is enabled, its filter (own or common)
    matches the post, and the post has not been sent there yet.
    """
    pool = await db.get_pool()
    rows = await pool.fetch(
        """
        SELECT g.group_id, g.owner_telegram_id, g.title
        FROM advertisements a
        JOIN telegram_groups g ON g.is_enabled
        JOIN users u ON u.telegram_id = g.owner_telegram_id AND u.auto_since <= a.publish_at
        JOIN LATERAL (
            SELECT * FROM group_filters f
            WHERE f.owner_telegram_id = g.owner_telegram_id AND (f.group_id = g.group_id OR f.group_id IS NULL)
            ORDER BY f.group_id NULLS LAST
            LIMIT 1
        ) f ON TRUE
        WHERE a.id = $1
          AND a.status = 'active'
          AND f.category_id = a.category_id
          AND (f.min_price IS NULL OR a.price >= f.min_price)
          AND (f.max_price IS NULL OR a.price <= f.max_price)
          AND f.tag_ids <@ ARRAY(SELECT at.tag_id FROM ad_tags at WHERE at.ad_id = a.id)
          AND NOT EXISTS (SELECT 1 FROM group_sent_ads s WHERE s.group_id = g.group_id AND s.ad_id = a.id);
        """,
        ad_id,
    )
    return [dict(row) for row in rows]


async def get_recent_ad_ids(hours: int) -> list[int]:
    """Active posts published in the last hours, oldest first."""
    pool = await db.get_pool()
    rows = await pool.fetch(
        """
        SELECT id FROM advertisements
        WHERE status = 'active' AND publish_at > now() - make_interval(hours => $1)
        ORDER BY publish_at;
        """,
        hours,
    )
    return [row["id"] for row in rows]


async def claim_delivery(group_id: int, ad_id: int) -> bool:
    """Mark the post as sent to the group. False if it already was, or the group is not linked anymore."""
    pool = await db.get_pool()
    result = await pool.execute(
        """
        INSERT INTO group_sent_ads (group_id, ad_id)
        SELECT group_id, $2 FROM telegram_groups WHERE group_id = $1
        ON CONFLICT DO NOTHING;
        """,
        group_id,
        ad_id,
    )
    return result == "INSERT 0 1"


async def release_delivery(group_id: int, ad_id: int) -> None:
    pool = await db.get_pool()
    await pool.execute("DELETE FROM group_sent_ads WHERE group_id = $1 AND ad_id = $2;", group_id, ad_id)
