import logging
from datetime import datetime, timedelta
from typing import Optional

from aiogram.enums import ParseMode
from apscheduler.jobstores.base import ConflictingIdError

from app.dispatcher import bot
from app.scheduler.startup import scheduler

log = logging.getLogger(__name__)


async def ad_filter_open(
        user_id: int,
) -> None:
    await bot.send_message(
        chat_id=user_id,
        text=(
            "<b>🔎 Вы снова можете использовать фильтрацию в свою группу.</b>"
        ),
        parse_mode=ParseMode.HTML,
    )


async def is_ad_filter_on_cooldown(
        user_id: int,
) -> Optional[datetime]:
    """
    Проверяет, может ли пользователь использовать команду для фильтрации.
    Если закрыто, возвращает время запуска, иначе None.
    """
    job = scheduler.get_job(f"ad_filter:{user_id}")

    return job.next_run_time if job else None


async def schedule_ad_filter(
        user_id: int,
        cooldown_hours: int = 24,
) -> bool:
    """
    Закрывает и создает задачу разрешения фильтраций, которая сработает в определенное время
    """
    try:
        run_date = datetime.now() + timedelta(hours=cooldown_hours)

        data = {
            "user_id": user_id,
        }

        scheduler.add_job(
            ad_filter_open,
            trigger="date",
            run_date=run_date,
            id=f"ad_filter:{user_id}",
            name=f"ad_filter:{user_id}",
            kwargs=data,
            replace_existing=True,
        )

        log.info(f"[SCHEDULER] Apscheduler started new job - 'ad_filter:{user_id}'!")
        return True

    except ConflictingIdError as e:
        log.warning(f"[SCHEDULER] Failed to start apscheduler job with id 'ad_filter:{user_id}' (exists): {e}")
        return False

    except Exception as e:
        log.critical(f"[SCHEDULER] Failed to start apscheduler job with id 'ad_filter:{user_id}': {e}")
        raise
