import logging
from datetime import datetime, timedelta
from urllib.parse import urlparse

import pytz
from aiogram import Bot
from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler_di import ContextSchedulerDecorator

from app.config import config
from app.dispatcher import bot

log = logging.getLogger(__name__)
redis_url = urlparse(config.REDIS_URL_SCHEDULER)

jobstores = {
    "default": RedisJobStore(
        host=redis_url.hostname,
        port=redis_url.port,
        password=redis_url.password,
        db=int(redis_url.path.strip("/"))
    )
}

# Scheduler + DI
scheduler = ContextSchedulerDecorator(AsyncIOScheduler(jobstores=jobstores))
scheduler.ctx.add_instance(bot, declared_class=Bot)


async def check_start() -> None:
    log.info(f"[SCHEDULER] Function started successfully!")


async def start_scheduler() -> None:
    """
    Start APScheduler and add a test task.
    """
    try:
        scheduler.start()

        moscow_tz = pytz.timezone("Europe/Moscow")

        run_date = datetime.now(tz=moscow_tz) + timedelta(seconds=5)
        scheduler.add_job(
            check_start(),
            trigger="date",
            run_date=run_date,
            id="check_start",
            name="check_start",
            replace_existing=True
        )

        log.info("[SCHEDULER] Apscheduler started successfully!")

    except Exception as e:
        log.critical(f"[SCHEDULER] Failed to start apscheduler: {e}")
        raise
