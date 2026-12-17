import logging

from app.db.pool import db

log = logging.getLogger(__name__)


async def get_tags_by_category(category_id: int) -> list[dict]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        "SELECT id, name FROM tags WHERE category_id = $1 ORDER BY name;",
        category_id,
    )
    return [dict(r) for r in rows]


async def get_tags(tag_ids: list[int]) -> list[dict]:
    if not tag_ids:
        return []

    pool = await db.get_pool()

    rows = await pool.fetch(
        "SELECT id, category_id, name FROM tags WHERE id = ANY($1::int[]) ORDER BY name;",
        tag_ids,
    )
    return [dict(r) for r in rows]


async def get_or_create_tags(conn, category_id: int, names: list[str], created_by: int) -> list[int]:
    """
    Return IDs of the tags with these names in the category, creating the missing ones.
    Runs on the given connection, so it can be part of a bigger transaction.
    """
    ids = []
    for name in names:
        row = await conn.fetchrow(
            """
            INSERT INTO tags (category_id, name, created_by)
            VALUES ($1, $2, $3)
            ON CONFLICT (category_id, name) DO UPDATE SET name = EXCLUDED.name
            RETURNING id;
            """,
            category_id,
            name,
            created_by,
        )
        ids.append(int(row["id"]))

    if names:
        log.info("[DB] Tags ensured in category %s: %s", category_id, names)

    return ids
