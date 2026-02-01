import logging
from typing import List

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_tag(
        category_id: int,
        name: str,
) -> int:
    """
    Создать тег в категории

    :return: id тега
    """
    log.debug(
        "[DB] Creating tag: category_id=%s, name=%s",
        category_id,
        name,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO tags (category_id, name)
            VALUES ($1, $2)
            ON CONFLICT DO NOTHING
            RETURNING id;
            """,
            category_id,
            name,
        )

    if not row:
        raise RuntimeError("Failed to create tag")

    tag_id = int(row["id"])

    log.info(
        "[DB] Tag created: tag_id=%s, category_id=%s",
        tag_id,
        category_id,
    )

    return tag_id


async def get_tags(tag_ids: List[int]) -> List[dict]:
    log.debug("[DB] Fetching tags: tag_ids=%s", tag_ids)

    if not tag_ids:
        return []

    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT id, category_id, name, created_at
        FROM tags
        WHERE id = ANY($1::int[])
        ORDER BY id;
        """,
        tag_ids,
    )

    return [dict(row) for row in rows]


async def get_tags_by_category(category_id: int) -> list[dict]:
    log.debug(
        "[DB] Fetching tags by category: category_id=%s",
        category_id,
    )

    pool = await db.get_pool()

    rows = await pool.fetch(
        """
        SELECT id, name
        FROM tags
        WHERE category_id = $1
        ORDER BY name;
        """,
        category_id,
    )

    return [dict(r) for r in rows]


async def tag_exists(tag_id: int) -> bool:
    log.debug("[DB] Check tag exists: tag_id=%s", tag_id)

    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        SELECT 1
        FROM tags
        WHERE id = $1;
        """,
        tag_id,
    )

    return row is not None


async def rename_tag(
        tag_id: int,
        new_name: str,
) -> bool:
    log.debug(
        "[DB] Renaming tag: tag_id=%s, new_name=%s",
        tag_id,
        new_name,
    )

    pool = await db.get_pool()

    result = await pool.execute(
        """
        UPDATE tags
        SET name = $2
        WHERE id = $1;
        """,
        tag_id,
        new_name,
    )

    updated = result != "UPDATE 0"

    log.info(
        "[DB] Tag renamed: tag_id=%s, success=%s",
        tag_id,
        updated,
    )

    return updated


async def delete_tag(tag_id: int) -> bool:
    log.debug("[DB] Deleting tag: tag_id=%s", tag_id)

    pool = await db.get_pool()

    result = await pool.execute(
        """
        DELETE FROM tags
        WHERE id = $1;
        """,
        tag_id,
    )

    deleted = result != "DELETE 0"

    log.info(
        "[DB] Tag deleted: tag_id=%s, success=%s",
        tag_id,
        deleted,
    )

    return deleted
