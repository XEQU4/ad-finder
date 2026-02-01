import logging
from app.db.pool import db

log = logging.getLogger(__name__)


async def set_group_tags(
    group_id: int,
    category_id: int,
    tag_ids: list[int],
) -> None:
    """
    Полностью перезаписать теги группы для одной категории

    :param group_id:    telegram chat id группы
    :param category_id: id категории в базе данных
    :param tag_ids:     id тегов данной категории
    """
    log.info(
        "[DB] Setting group tags: group_id=%s, category_id=%s, tag_ids=%s",
        group_id,
        category_id,
        tag_ids,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                DELETE FROM group_filters
                WHERE group_id = $1;
                """,
                group_id,
            )

            log.debug(
                "[DB] Old group filters deleted: group_id=%s",
                group_id,
            )

            for tag_id in tag_ids:
                await conn.execute(
                    """
                    INSERT INTO group_filters (group_id, category_id, tag_id)
                    VALUES ($1, $2, $3)
                    ON CONFLICT DO NOTHING;
                    """,
                    group_id,
                    category_id,
                    tag_id,
                )

                log.debug(
                    "[DB] Group filter inserted: group_id=%s, category_id=%s, tag_id=%s",
                    group_id,
                    category_id,
                    tag_id,
                )

    log.info(
        "[DB] Group tags updated successfully: group_id=%s, tags_count=%s",
        group_id,
        len(tag_ids),
    )


async def get_group_tag_ids(group_id: int) -> list[int]:
    """
    Возвращает все id тегов, которых использует данная группа

    :param group_id:    telegram chat id группы
    :return:            список id тегов
    """
    log.debug(
        "[DB] Fetching group tag ids: group_id=%s",
        group_id,
    )

    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT tag_id
        FROM group_filters
        WHERE group_id = $1;
        """,
        group_id,
    )

    log.debug(
        "[DB] Group tag ids: group_id=%s, tag_ids=%s",
        group_id,
        [r["tag_id"] for r in rows],
    )

    return [r["tag_id"] for r in rows]
