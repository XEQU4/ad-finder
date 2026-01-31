import logging
from datetime import datetime, timedelta
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def get_last_history_request(
    group_id: int,
) -> Optional[datetime]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT requested_at
            FROM history_requests
            WHERE group_id = $1
            ORDER BY requested_at DESC
            LIMIT 1;
            """,
            group_id,
        )

    return row["requested_at"] if row else None


async def log_history_request(group_id: int) -> None:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO history_requests (group_id)
            VALUES ($1);
            """,
            group_id,
        )


def history_request_allowed(
    last_request: Optional[datetime],
    cooldown_hours: int = 24,
) -> bool:
    if not last_request:
        return True

    return (
        datetime.now() - last_request >= timedelta(hours=cooldown_hours)
    )


# last = await get_last_history_request(group_id)
#
# if not history_request_allowed(last):
#     raise CooldownError("Историю можно запрашивать раз в 24 часа")
#
# # делаем выгрузку объявлений
#
# await log_history_request(group_id)