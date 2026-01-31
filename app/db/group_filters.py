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
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():

            # 1️⃣ удаляем ВСЕ фильтры этой группы (категория одна)
            await conn.execute(
                """
                DELETE FROM group_filters
                WHERE group_id = $1;
                """,
                group_id,
            )

            # 2️⃣ если тегов нет — сохраняем ТОЛЬКО категорию
            if not tag_ids:
                await conn.execute(
                    """
                    INSERT INTO group_filters (group_id, category_id, tag_id)
                    VALUES ($1, $2, NULL)
                    ON CONFLICT DO NOTHING;
                    """,
                    group_id,
                    category_id,
                )
                return

            # 3️⃣ иначе — вставляем теги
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


async def get_group_tag_ids(group_id: int) -> list[int]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT tag_id
        FROM group_filters
        WHERE group_id = $1;
        """,
        group_id,
    )

    return [r["tag_id"] for r in rows]
