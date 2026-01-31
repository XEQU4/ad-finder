import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_category(name: str) -> int:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO categories (name)
            VALUES ($1)
            RETURNING id;
            """,
            name,
        )

    if not row:
        raise RuntimeError("Failed to create category")

    return int(row["id"])


async def get_category(category_id: int) -> Optional[dict]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, name, is_active
            FROM categories
            WHERE id = $1;
            """,
            category_id,
        )

    return dict(row) if row else None


async def get_active_categories() -> list[dict]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, name
            FROM categories
            WHERE is_active = TRUE
            ORDER BY name;
            """
        )

    return [dict(r) for r in rows]


async def get_all_categories() -> list[dict]:
    """
    Только для админа
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, name, is_active
            FROM categories
            ORDER BY name;
            """
        )

    return [dict(r) for r in rows]


async def deactivate_category(category_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE categories
            SET is_active = FALSE
            WHERE id = $1;
            """,
            category_id,
        )

    return result != "UPDATE 0"


async def activate_category(category_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE categories
            SET is_active = TRUE
            WHERE id = $1;
            """,
            category_id,
        )

    return result != "UPDATE 0"
