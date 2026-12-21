"""Turns a confirmed (and paid, if posts are paid) draft into a post."""
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.config import config
from app.db.ads import create_scheduled_ad
from app.keyboards.user_ikb import UserIKB
from app.scheduler.ad_publish import publish_ad, schedule_publish
from app.services.roles import max_waiting_posts
from app.utils.parsing import format_dt

log = logging.getLogger(__name__)

# A post scheduled closer than this is published right away
PUBLISH_NOW_WINDOW = timedelta(seconds=30)


def is_later(draft: dict) -> bool:
    """The post waits for publication (and counts against the limit), not published right away."""
    return datetime.fromisoformat(draft["publish_at"]) - datetime.now(timezone.utc) >= PUBLISH_NOW_WINDOW


async def create_from_draft(user_id: int, draft: dict, payment_id: int | None = None) -> int:
    return await create_scheduled_ad(
        owner_telegram_id=user_id,
        category_id=draft["category_id"],
        description=draft["description"],
        price=draft["price"],
        publish_at=datetime.fromisoformat(draft["publish_at"]),
        tag_ids=[int(tag_id) for tag_id in draft.get("tags", {})],
        new_tag_names=draft.get("new_tags", []),
        media=[tuple(item) for item in draft.get("media", [])],
        active_days=draft["active_days"],
        contact=draft.get("contact"),
        payment_id=payment_id,
        max_waiting=await max_waiting_posts(user_id) if is_later(draft) else None,
    )


async def _tell(bot: Bot, user_id: int, text: str, menu: bool = True) -> None:
    """The post must go out even if its author can't be reached, so errors are only logged."""
    try:
        await bot.send_message(user_id, text, reply_markup=UserIKB.back_to_menu() if menu else None)
    except TelegramAPIError as e:
        log.warning(f"[publishing] Message to {user_id} was not sent: {e}")


async def launch(bot: Bot, user_id: int, ad_id: int, publish_at: datetime) -> None:
    """Publish a created post now or schedule it, and tell the author."""
    if publish_at - datetime.now(timezone.utc) < PUBLISH_NOW_WINDOW:
        await _tell(bot, user_id, "⏳ Публикую пост…", menu=False)
        # publish_ad tells the user the result itself
        if not await publish_ad(ad_id):
            await _tell(
                bot, user_id, "Сейчас не получилось опубликовать пост. Бот попробует ещё раз через несколько минут.",
            )
        return

    schedule_publish(ad_id, publish_at)
    await _tell(
        bot,
        user_id,
        f"🕓 <b>Пост #{ad_id} выйдет {format_dt(publish_at, config.TIMEZONE)}.</b>\n\n"
        "Он в разделе «🕓 Ожидают публикации»: там можно сменить время, опубликовать сразу или удалить.",
    )
