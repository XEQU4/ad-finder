import logging
from datetime import timezone
from urllib.parse import urlparse

from aiogram import Bot
from apscheduler.jobstores.redis import RedisJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler_di import ContextSchedulerDecorator

from app.config import config
from app.dispatcher import bot

log = logging.getLogger(__name__)
redis_url = urlparse(config.REDIS_URL_SCHEDULER)

# Jobs are kept in Redis, so scheduled publications survive a restart of the bot
jobstores = {
    "default": RedisJobStore(
        host=redis_url.hostname or "localhost",
        port=redis_url.port or 6379,
        password=redis_url.password,
        db=int(redis_url.path.strip("/") or 0),
    )
}

# If the bot was down when a job had to run, run it as soon as the bot is back
job_defaults = {
    "misfire_grace_time": None,
    "coalesce": True,
}

# Scheduler + DI
scheduler = ContextSchedulerDecorator(
    AsyncIOScheduler(jobstores=jobstores, job_defaults=job_defaults, timezone=timezone.utc)
)
scheduler.ctx.add_instance(bot, declared_class=Bot)


async def start_scheduler() -> None:
    try:
        scheduler.start()
        log.info("[SCHEDULER] Apscheduler started successfully!")
    except Exception as e:
        log.critical(f"[SCHEDULER] Failed to start apscheduler: {e}")
        raise
