import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_category(name: str) -> Optional[int]:
    """
    Create a category.

    :return: ID of the new category, or None if a category with this name (case-insensitive) exists.
    """
    pool = await db.get_pool()

    row = await pool.fetchrow(
        """
        INSERT INTO categories (name)
        SELECT $1::text
        WHERE NOT EXISTS (SELECT 1 FROM categories WHERE lower(name) = lower($1::text))
        ON CONFLICT DO NOTHING
        RETURNING id;
        """,
        name,
    )

    if row:
        log.info("[DB] Category created: id=%s, name=%s", row["id"], name)
        return int(row["id"])

    log.info("[DB] Category already exists: name=%s", name)
    return None


async def get_category(category_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    row = await pool.fetchrow(
        "SELECT id, name, is_active FROM categories WHERE id = $1;",
        category_id,
    )
    return dict(row) if row else None


async def get_active_categories() -> list[dict]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        "SELECT id, name FROM categories WHERE is_active ORDER BY name;"
    )
    return [dict(r) for r in rows]


async def get_all_categories() -> list[dict]:
    pool = await db.get_pool()

    rows = await pool.fetch(
        "SELECT id, name, is_active FROM categories ORDER BY name;"
    )
    return [dict(r) for r in rows]


async def set_category_active(category_id: int, is_active: bool) -> bool:
    """Turn a category on or off. Posts of a disabled category stay, but it can't be chosen anymore."""
    pool = await db.get_pool()

    result = await pool.execute(
        "UPDATE categories SET is_active = $2 WHERE id = $1;",
        category_id,
        is_active,
    )

    log.info("[DB] Category %s set active=%s", category_id, is_active)
    return result != "UPDATE 0"
