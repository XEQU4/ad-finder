"""Pause between filtering runs of one user (FILTER_COOLDOWN_HOURS)."""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.config import config
from app.dispatcher import bot
from app.scheduler.startup import scheduler
from app.utils.notify import send_to_user

log = logging.getLogger(__name__)


def _job_id(user_id: int) -> str:
    return f"ad_filter:{user_id}"


async def ad_filter_open(user_id: int) -> None:
    await send_to_user(bot, "<b>🔎 Вы снова можете отправить подборку объявлений в свою группу.</b>", user_id)


def filter_cooldown_until(user_id: int) -> Optional[datetime]:
    """When the user can filter again, or None if they can do it now."""
    job = scheduler.get_job(_job_id(user_id))
    return job.next_run_time if job else None


def start_filter_cooldown(user_id: int) -> datetime:
    run_at = datetime.now(timezone.utc) + timedelta(hours=config.FILTER_COOLDOWN_HOURS)

    scheduler.add_job(
        ad_filter_open,
        trigger="date",
        run_date=run_at,
        id=_job_id(user_id),
        name=_job_id(user_id),
        kwargs={"user_id": user_id},
        replace_existing=True,
    )

    log.info(f"[SCHEDULER] Filtering cooldown for {user_id} until {run_at}")
    return run_at


def reset_filter_cooldown(user_id: int) -> None:
    """Give the run back, e.g. when nothing could be delivered to the group."""
    job = scheduler.get_job(_job_id(user_id))
    if job:
        job.remove()
