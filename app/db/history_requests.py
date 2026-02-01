import logging
from datetime import datetime, timedelta
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def get_last_history_request(
    group_id: int,
) -> Optional[datetime]:
    """
    Используется для получения времени последнего использования
    команды для отфильтровки в свою группу

    :param group_id:    telegram chat id группы
    :return:            datetime | None
    """
    log.debug("[DB] Fetching last history request: group_id=%s", group_id)

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT requested_at
            FROM history_requests
            WHERE group_id = $1;
            """,
            group_id,
        )

    if row:
        log.info(
            "[DB] Last history request found: group_id=%s, requested_at=%s",
            group_id,
            row["requested_at"],
        )
        return row["requested_at"]

    log.info(
        "[DB] No history request found: group_id=%s",
        group_id,
    )
    return None


async def log_history_request(
        group_id: int
) -> None:
    """
    Используется

    :param group_id:
    :return:
    """
    log.debug(
        "[DB] Logging history request: group_id=%s",
        group_id,
    )

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO history_requests (group_id, requested_at)
            VALUES ($1, NOW())
            ON CONFLICT (group_id)
            DO UPDATE SET requested_at = EXCLUDED.requested_at;
            """,
            group_id,
        )

    log.info(
        "[DB] History request logged/updated: group_id=%s",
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