import logging
from typing import Iterable, Literal

from app.db.pool import db

log = logging.getLogger(__name__)

MediaType = Literal["photo", "video"]


async def add_ad_media(
        ad_id: int,
        file_id: str,
        media_type: MediaType,
        position: int = 0,
) -> int:
    """
    Добавить одно медиа к объявлению.
    Возвращает id записи.
    """
    if media_type not in ("photo", "video"):
        raise ValueError("Invalid media_type")

    log.debug(
        "[DB] Adding ad media: ad_id=%s, media_type=%s, position=%s",
        ad_id,
        media_type,
        position,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO ad_media (ad_id, file_id, media_type, position)
            VALUES ($1, $2, $3, $4)
            RETURNING id;
            """,
            ad_id,
            file_id,
            media_type,
            position,
        )

    if not row:
        log.error(
            "[DB] Failed to insert ad media: ad_id=%s, file_id=%s",
            ad_id,
            file_id,
        )

        raise RuntimeError("Не удалось добавить медиа")

    log.info(
        "[DB] Ad media added: ad_media_id=%s, ad_id=%s",
        row["id"],
        ad_id,
    )

    return int(row["id"])


async def add_ad_media_bulk(
        ad_id: int,
        media: Iterable[tuple[str, MediaType]],
) -> None:
    """
    Добавляет список медиа.
    media = [(file_id, media_type), ...]
    """
    pool = await db.get_pool()

    values = [
        (ad_id, file_id, media_type, position)
        for position, (file_id, media_type) in enumerate(media)
    ]

    log.debug(
        "[DB] Bulk adding ad media: ad_id=%s, items=%s",
        ad_id,
        len(values),
    )

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.executemany(
                """
                INSERT INTO ad_media (ad_id, file_id, media_type, position)
                VALUES ($1, $2, $3, $4);
                """,
                values,
            )

    log.info(
        "[DB] Bulk ad media added: ad_id=%s, items=%s",
        ad_id,
        len(values),
    )


async def get_ad_media(
        ad_id: int
) -> list[dict]:
    """
    Возвращает список медиа объявления
    в правильном порядке.
    """
    log.debug(
        "[DB] Fetching ad media: ad_id=%s",
        ad_id,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT file_id, media_type
            FROM ad_media
            WHERE ad_id = $1
            ORDER BY position ASC;
            """,
            ad_id,
        )

    log.debug(
        "[DB] Ad media fetched: ad_id=%s, count=%s",
        ad_id,
        len(rows),
    )

    return [
        {
            "file_id": r["file_id"],
            "media_type": r["media_type"],
        }
        for r in rows
    ]


async def delete_ad_media(
        ad_id: int
) -> int:
    """
    Удаляет все медиа объявления.
    Возвращает количество удалённых записей.
    """
    log.debug(
        "[DB] Deleting ad media: ad_id=%s",
        ad_id,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM ad_media
            WHERE ad_id = $1;
            """,
            ad_id,
        )

    deleted_count = int(result.split()[-1])

    if deleted_count > 0:
        log.info(
            "[DB] Ad media deleted: ad_id=%s, count=%s",
            ad_id,
            deleted_count,
        )
    else:
        log.debug(
            "[DB] No ad media to delete: ad_id=%s",
            ad_id,
        )

    return deleted_count
