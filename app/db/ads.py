import logging
from datetime import datetime
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_ad(
        owner_telegram_id: int,
        category_id: int,
        description: Optional[str],
        price: float,
        expires_at: datetime,
) -> int:
    """
    Используется при созданий постов от пользователей

    Используется таблица - advertisements

    :param owner_telegram_id:   telegram id владельца нового поста
    :param category_id:         id категорий из базы данных
    :param description:         текст поста
    :param price:               цена товара в посте
    :param expires_at:          до какого числа будет активен пост
    :return:                    id поста в базе данных | Exception
    """
    log.debug(
        "[DB] Creating ad: owner_telegram_id=%s, category_id=%s, price=%s, expires_at=%s",
        owner_telegram_id,
        category_id,
        price,
        expires_at,
    )

    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO advertisements (
            owner_telegram_id,
            category_id,
            description,
            price,
            currency,
            status,
            expires_at
        )
        VALUES (
            $1, 
            $2,
            $3, 
            $4, 
            'RUB',
            'active',
            $5
        )
        RETURNING id;
        """,
        owner_telegram_id,
        category_id,
        description,
        price,
        expires_at,
    )

    if not row:
        log.error(
            "[DB] Failed to create ad: owner_telegram_id=%s, category_id=%s",
            owner_telegram_id,
            category_id,
        )

        raise RuntimeError("Failed to create ad")

    log.info(
        "[DB] Ad created: ad_id=%s, owner_telegram_id=%s",
        row["id"],
        owner_telegram_id,
    )

    return int(row["id"])


async def add_tags_to_ad(
        ad_id: int,
        tag_ids: list[int]
) -> None:
    """
    Используется для добавления тегов определенному объявлению,
    которые есть в таблице tags

    Используется таблицы Many-to-many - ad_tags

    :param ad_id:       id объявления из базы данных
    :param tag_ids:     id тегов из таблицы tags
    """
    log.debug(
        "[DB] Adding tags to ad: ad_id=%s, tags=%s",
        ad_id,
        tag_ids,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        for tag_id in tag_ids:
            await conn.execute(
                """
                INSERT INTO ad_tags (
                    ad_id,
                    tag_id
                )
                VALUES (
                    $1, 
                    $2
                )
                ON CONFLICT DO NOTHING;
                """,
                ad_id,
                tag_id,
            )

    log.info(
        "[DB] Tags added to ad: ad_id=%s, count=%s",
        ad_id,
        len(tag_ids),
    )


async def set_ad_status(
        ad_id: int,
        status: str
) -> None:
    """
    Используется для изменения статуса поста в базе данных active | expired

    Используется таблица - advertisements

    :param ad_id:       id объявления из базы данных
    :param status:      active | expired
    """
    log.debug(
        "[DB] Updating ad status: ad_id=%s, status=%s",
        ad_id,
        status,
    )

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

    log.info(
        "[DB] Ad status updated: ad_id=%s, status=%s",
        ad_id,
        status,
    )


async def expire_ads() -> int:
    """
    Используется для изменения статуса поста в базе данных с active на expired,
    а именно те посты, у которых прошел срок активности. Нужно использовать
    в скедулере

    :return:    количество просроченных постов
    """
    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE advertisements
        SET status = 'expired'
        WHERE status = 'active' AND expires_at < now();
        """
    )

    expired_count = int(result.split()[-1])

    log.info("[DB] Expired ads: %s", expired_count)

    return expired_count


async def get_ad(
        ad_id: int
) -> Optional[dict]:
    """
    Возвращает все данные поста из базы данных по его id

    :param ad_id:   id поста в базе данных
    :return:        словарь данных
    """
    log.debug(
        "[DB] Fetching ad: ad_id=%s",
        ad_id,
    )

    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT *
        FROM advertisements
        WHERE id = $1;
        """,
        ad_id,
    )

    if row:
        log.debug("[DB] Ad found: ad_id=%s", ad_id)
    else:
        log.debug("[DB] Ad not found: ad_id=%s", ad_id)

    return dict(row) if row else None


async def get_ads_for_group(
        group_id: int,
        min_price: int | None = None,
        max_price: int | None = None,
        limit: int = 20,
) -> list[dict]:
    """
    Возвращает отфильтрованный, готовый к использованию список постов
    для отправки в группу пользователя по выбранным его фильтрам

    :param group_id:    telegram chat id группы
    :param min_price:   минимальная цена товара в постах
    :param max_price:   максимальная цена товара в постах
    :param limit:       максимальное количество постов для возвращения
    :return:            список со словарями, содержащие данные постов
    """
    log.debug(
        "[DB] Fetching ads for group: group_id=%s, min_price=%s, max_price=%s, limit=%s",
        group_id,
        min_price,
        max_price,
        limit,
    )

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
        
        WHERE a.status = 'active'
          AND ($2::int IS NULL OR a.price >= $2)
          AND ($3::int IS NULL OR a.price <= $3)
        
          AND (
                -- у группы нет тегов
                NOT EXISTS (
                    SELECT 1
                    FROM group_filters gf2
                    WHERE gf2.group_id = $1
                      AND gf2.category_id = a.category_id
                      AND gf2.tag_id IS NOT NULL
                )
        
                OR
        
                -- есть хотя бы один общий тег
                EXISTS (
                    SELECT 1
                    FROM ad_tags at
                    JOIN group_filters gf3
                      ON gf3.tag_id = at.tag_id
                    WHERE at.ad_id = a.id
                      AND gf3.group_id = $1
                )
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

    log.info(
        "[DB] Ads fetched for group: group_id=%s, count=%s",
        group_id,
        len(rows),
    )

    return [dict(r) for r in rows]
