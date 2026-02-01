import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_category(
        name: str
) -> int:
    """
    Используется для создания новой категорий

    :param name:    название новой категорий
    :return:        id новой категорий | None
    """
    log.debug("[DB] Creating category: name=%s", name)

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
        log.error("[DB] Failed to create category: name=%s", name)

        raise RuntimeError("Failed to create category")

    log.info("[DB] Category created: category_id=%s, name=%s", row["id"], name)

    return int(row["id"])


async def get_category(
        category_id: int
) -> Optional[dict]:
    """
    Используется для получения данных или проверки существования категорий

    :param category_id: id категорий из базы данных
    :return:            словарь с данными категорий | None
    """
    log.debug("[DB] Fetching category: category_id=%s", category_id)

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

    if row:
        log.debug("[DB] Category found: category_id=%s", category_id)
    else:
        log.debug("[DB] Category not found: category_id=%s", category_id)

    return dict(row) if row else None


async def get_active_categories() -> list[dict]:
    """
    Используется для получения данных всех активных категории

    :return: список с данными категории в виде словарей | None
    """
    log.debug("[DB] Fetching active categories")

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

    log.info("[DB] Active categories fetched: count=%s", len(rows))

    return [dict(r) for r in rows]


async def get_all_categories() -> list[dict]:
    """
    Используется для получения данных всех категории

    :return: список с данными категории в виде словарей | None
    """
    log.warning("[DB] Fetching ALL categories (admin)")

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, name, is_active
            FROM categories
            ORDER BY name;
            """
        )

    log.info("[DB] All categories fetched: count=%s", len(rows))

    return [dict(r) for r in rows]


async def deactivate_category(category_id: int) -> bool:
    """
    Используется для отключения категорий

    :param category_id: id категорий из базы данных
    :return:            True | False
    """
    log.debug("[DB] Deactivating category: category_id=%s", category_id)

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

    if result != "UPDATE 0":
        log.info("[DB] Category deactivated: category_id=%s", category_id)
    else:
        log.warning("[DB] Category not found for deactivation: category_id=%s", category_id)

    return result != "UPDATE 0"


async def activate_category(category_id: int) -> bool:
    """
    Используется для включения категорий

    :param category_id: id категорий из базы данных
    :return:            True | False
    """
    log.debug("[DB] Activating category: category_id=%s", category_id)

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

    if result != "UPDATE 0":
        log.info("[DB] Category activated: category_id=%s", category_id)
    else:
        log.warning("[DB] Category not found for activation: category_id=%s", category_id)

    return result != "UPDATE 0"
