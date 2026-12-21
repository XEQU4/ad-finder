"""Sends every new post to the groups of users with automatic selection on, if the group's filter matches it."""
import asyncio
import contextlib
import html
import logging
from collections import defaultdict

from aiogram import Bot

from app.db.ads import get_ad
from app.db.filters import claim_delivery, find_groups_for_ad, get_recent_ad_ids, release_delivery
from app.redis.functions import first_time
from app.services.posts import GROUP_SEND_DELAY, send_ad
from app.utils.notify import send_to_user

log = logging.getLogger(__name__)

RESTORE_HOURS = 24

# Deliveries run in the background; keep references so the tasks are not garbage-collected
tasks: set[asyncio.Task] = set()

# One post at a time per group, with a pause (Telegram allows about 20 messages per minute in a group),
# and a limited number of groups at once
_group_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
_sending = asyncio.Semaphore(10)


def start_delivery(bot: Bot, ad_id: int) -> None:
    task = asyncio.create_task(deliver_ad(bot, ad_id))
    tasks.add(task)
    task.add_done_callback(tasks.discard)


async def deliver_ad(bot: Bot, ad_id: int) -> None:
    try:
        groups = await find_groups_for_ad(ad_id)
    except Exception:
        log.exception(f"[deliver_ad] Groups for ad {ad_id} were not found")
        return

    results = await asyncio.gather(
        *(_deliver_to_group(bot, ad_id, group) for group in groups), return_exceptions=True,
    )
    for group, result in zip(groups, results, strict=True):
        if isinstance(result, Exception):
            log.error(f"[deliver_ad] Ad {ad_id}, group {group['group_id']}: {result!r}")


async def _deliver_to_group(bot: Bot, ad_id: int, group: dict) -> None:
    group_id = group["group_id"]

    async with _group_locks[group_id]:
        ad = await get_ad(ad_id)  # it may have been taken down while waiting for its turn
        if not ad or ad["status"] != "active" or not await claim_delivery(group_id, ad_id):
            return

        try:
            async with _sending:
                await send_ad(bot, group_id, ad)
        except Exception as e:
            log.warning(f"[auto_delivery] Ad {ad_id} was not sent to group {group_id}: {e}")
            await release_delivery(group_id, ad_id)
            await _warn_owner(bot, group)
            return

        await asyncio.sleep(GROUP_SEND_DELAY)


async def _warn_owner(bot: Bot, group: dict) -> None:
    """At most once a day per group."""
    if not await first_time(f"auto_failed:{group['group_id']}", 24 * 60 * 60):
        return
    title = html.escape(group["title"] or str(group["group_id"]))
    with contextlib.suppress(Exception):
        await send_to_user(
            bot,
            f"⚠️ Не получилось отправить объявление в группу «{title}».\n\n"
            "Проверьте, что бот есть в группе и может отправлять сообщения, фото и видео. "
            "Потом нажмите «🔄 Обновить» в «📦 Мои группы».",
            group["owner_telegram_id"],
        )


async def restore_deliveries(bot: Bot) -> None:
    """After a restart: send recent posts to the groups that did not get them."""
    for ad_id in await get_recent_ad_ids(RESTORE_HOURS):
        start_delivery(bot, ad_id)
