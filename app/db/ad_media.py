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
        raise RuntimeError("Не удалось добавить медиа")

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

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.executemany(
                """
                INSERT INTO ad_media (ad_id, file_id, media_type, position)
                VALUES ($1, $2, $3, $4);
                """,
                values,
            )


async def get_ad_media(ad_id: int) -> list[dict]:
    """
    Возвращает список медиа объявления
    в правильном порядке.
    """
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

    return [
        {
            "file_id": r["file_id"],
            "media_type": r["media_type"],
        }
        for r in rows
    ]


async def delete_ad_media(ad_id: int) -> int:
    """
    Удаляет все медиа объявления.
    Возвращает количество удалённых записей.
    """
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            DELETE FROM ad_media
            WHERE ad_id = $1;
            """,
            ad_id,
        )

    # result вида: "DELETE 3"
    return int(result.split()[-1])

