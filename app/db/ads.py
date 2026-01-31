import logging
from datetime import datetime
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_ad(
    user_id: int,
    category_id: int,
    title: str,
    description: Optional[str],
    price: float,
    expires_at: datetime,
) -> int:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO advertisements (
            user_id,
            category_id,
            title,
            description,
            price,
            currency,
            status,
            publish_at,
            expires_at
        )
        VALUES (
            $1, $2, $3, $4, $5, 'RUB',
            'pending',
            now(),
            $6
        )
        RETURNING id;
        """,
        user_id,
        category_id,
        title,
        description,
        price,
        expires_at,
    )

    if not row:
        raise RuntimeError("Failed to create ad")

    return int(row["id"])


async def add_tags_to_ad(ad_id: int, tag_ids: list[int]) -> None:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        for tag_id in tag_ids:
            await conn.execute(
                """
                INSERT INTO ad_tags (ad_id, tag_id)
                VALUES ($1, $2)
                ON CONFLICT DO NOTHING;
                """,
                ad_id,
                tag_id,
            )


async def set_ad_status(ad_id: int, status: str) -> None:
    pool = await db.get_pool()

    await pool.execute(
        """
        UPDATE advertisements
        SET status = $2
        WHERE id = $1;
        """,
        ad_id,
        status,
    )


async def expire_ads() -> int:
    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE advertisements
        SET status = 'expired'
        WHERE status = 'active' AND expires_at < now();
        """
    )

    return int(result.split()[-1])


async def get_ad(ad_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT *
        FROM advertisements
        WHERE id = $1;
        """,
        ad_id,
    )

    return dict(row) if row else None


async def get_ads_for_group(
    group_id: int,
    *,
    min_price: int | None = None,
    max_price: int | None = None,
    limit: int = 20,
) -> list[dict]:

    pool = await db.get_pool()

    sql = """
        SELECT
            a.id,
            a.title,
            a.description,
            a.price,
            a.currency,
            a.created_at
        FROM advertisements a

        JOIN group_filters gf
            ON gf.group_id = $1
           AND gf.category_id = a.category_id

        LEFT JOIN ad_tags at
            ON at.ad_id = a.id

        WHERE a.status = 'active'
          AND ($2::int IS NULL OR a.price >= $2)
          AND ($3::int IS NULL OR a.price <= $3)

        GROUP BY a.id

        HAVING (
            -- у группы нет тегов
            COUNT(gf.tag_id) = 0

            OR

            -- объявление содержит все теги группы
            COUNT(DISTINCT at.tag_id) = COUNT(DISTINCT gf.tag_id)
        )

        ORDER BY a.created_at DESC
        LIMIT $4;
    """

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            sql,
            group_id,
            min_price,
            max_price,
            limit,
        )

    return [dict(r) for r in rows]
