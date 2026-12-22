"""
Scheduled publication and expiry of posts.

Jobs store only the post ID; everything else is read from the database when the job runs,
so a post cancelled in the meantime is simply skipped.
"""
import contextlib
import logging
from datetime import datetime, timedelta, timezone

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from apscheduler.jobstores.base import JobLookupError

from app.config import config
from app.db import ads as ads_db
from app.dispatcher import bot
from app.scheduler.startup import scheduler
from app.services.auto_delivery import start_delivery
from app.services.posts import message_link, send_ad_messages
from app.utils.notify import send_to_owner, send_to_user
from app.utils.parsing import format_dt

log = logging.getLogger(__name__)

# When the channel is unavailable (bot removed, no rights), try again later
PUBLISH_RETRY_MINUTES = 10


def _publish_job_id(ad_id: int) -> str:
    return f"ad_publish:{ad_id}"


def _expire_job_id(ad_id: int) -> str:
    return f"ad_expire:{ad_id}"


async def publish_ad(ad_id: int) -> bool:
    """Post a waiting ad to the channel, make it active for the chosen period and tell the author."""
    ad = await ads_db.get_ad(ad_id)
    if not ad or ad["status"] != "scheduled":
        log.info(f"[publish_ad] Ad {ad_id} is not waiting for publication, skipped")
        return False

    if config.CHANNEL is None:
        schedule_publish(ad_id, datetime.now(timezone.utc) + timedelta(minutes=PUBLISH_RETRY_MINUTES))
        return False

    try:
        messages = await send_ad_messages(bot, config.CHANNEL, ad)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.error(f"[publish_ad] Cannot post ad {ad_id} to the channel {config.CHANNEL}: {e}")
        retry_at = datetime.now(timezone.utc) + timedelta(minutes=PUBLISH_RETRY_MINUTES)
        schedule_publish(ad_id, retry_at)
        await send_to_owner(
            bot,
            f"⚠️ Не получается опубликовать пост #{ad_id} в канал: <code>{e}</code>\n"
            f"Проверьте, что бот администратор канала с правом публикации, или смените канал: /menu → 📣 Канал. "
            f"Следующая попытка через {PUBLISH_RETRY_MINUTES} минут.",
        )
        return False

    expires_at = datetime.now(timezone.utc) + timedelta(days=ad["active_days"] or config.AD_ACTIVE_DAYS)
    message = messages[0]
    if not await ads_db.mark_published(ad_id, message.chat.id, [m.message_id for m in messages], expires_at):
        # The author deleted the post while it was being sent
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.delete_messages(message.chat.id, [m.message_id for m in messages])
        return False

    schedule_expire(ad_id, expires_at)
    log.info(f"[publish_ad] Ad {ad_id} published, message {message.message_id}")
    start_delivery(bot, ad_id)

    link = message_link(f"@{message.chat.username}" if message.chat.username else message.chat.id, message.message_id)
    title = f'✅ <b>Ваш пост <a href="{link}">опубликован</a>.</b>' if link else "✅ <b>Ваш пост опубликован.</b>"
    await send_to_user(
        bot,
        f"{title}\n\n"
        f"Он участвует в подборках до {format_dt(expires_at, config.TIMEZONE)}. "
        f"Теперь можно создать новый пост.",
        ad["owner_telegram_id"],
    )
    return True


async def expire_ad(ad_id: int) -> None:
    """The post stops taking part in filtering; the author is told about it."""
    ad = await ads_db.get_ad(ad_id)
    if not ad or not await ads_db.mark_expired(ad_id):
        return

    log.info(f"[expire_ad] Ad {ad_id} expired")
    await send_to_user(
        bot,
        f"🗃 <b>Срок показа вашего поста #{ad_id} закончился.</b>\n"
        f"Он больше не попадает в подборки других пользователей.",
        ad["owner_telegram_id"],
    )


def schedule_publish(ad_id: int, run_at: datetime) -> None:
    scheduler.add_job(
        publish_ad,
        trigger="date",
        run_date=run_at,
        id=_publish_job_id(ad_id),
        name=_publish_job_id(ad_id),
        kwargs={"ad_id": ad_id},
        replace_existing=True,
    )
    log.info(f"[SCHEDULER] Publication of ad {ad_id} scheduled at {run_at}")


def schedule_expire(ad_id: int, run_at: datetime) -> None:
    scheduler.add_job(
        expire_ad,
        trigger="date",
        run_date=run_at,
        id=_expire_job_id(ad_id),
        name=_expire_job_id(ad_id),
        kwargs={"ad_id": ad_id},
        replace_existing=True,
    )


def cancel_jobs(ad_id: int) -> None:
    for job_id in (_publish_job_id(ad_id), _expire_job_id(ad_id)):
        with contextlib.suppress(JobLookupError):
            scheduler.remove_job(job_id)


async def restore_jobs() -> None:
    """
    Make sure every waiting post has a publication job and every active one has an expiry job
    (for example, after the scheduler's Redis was cleared).
    """
    now = datetime.now(timezone.utc)
    restored = 0

    for ad in await ads_db.get_ads_by_status("scheduled"):
        if not scheduler.get_job(_publish_job_id(ad["id"])):
            schedule_publish(ad["id"], max(ad["publish_at"], now))
            restored += 1

    for ad in await ads_db.get_ads_by_status("active"):
        if ad["expires_at"] is None or ad["expires_at"] <= now:
            await expire_ad(ad["id"])
        elif not scheduler.get_job(_expire_job_id(ad["id"])):
            schedule_expire(ad["id"], ad["expires_at"])
            restored += 1

    if restored:
        log.warning(f"[SCHEDULER] Restored {restored} missing jobs")
