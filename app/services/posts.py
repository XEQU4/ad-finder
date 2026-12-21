"""Building and sending posts: to the channel, to a preview in private chat, to a user's group."""
import asyncio
import html
import logging
from typing import Awaitable, Callable, TypeVar

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import Message
from aiogram.utils.media_group import MediaGroupBuilder

from app.utils.parsing import format_price

log = logging.getLogger(__name__)

T = TypeVar("T")

# Captions of photos and videos are limited to 1024 characters, text messages to 4096.
# The rest of the post (price, category, hashtags) needs room too.
MAX_DESCRIPTION_WITH_MEDIA = 800
MAX_DESCRIPTION_TEXT_ONLY = 3500

# Telegram allows about 20 messages per minute in one group
GROUP_SEND_DELAY = 3.5


def format_ad_text(ad: dict) -> str:
    """HTML text of a post. User input is escaped."""
    hashtags = " ".join(f"#{tag}" for tag in ad.get("tags", []))

    text = (
        f"{html.escape(ad['description'])}\n\n"
        f"💰 <b>Цена:</b> {format_price(ad['price'])}\n"
        f"📂 <b>Категория:</b> {html.escape(ad['category_name'])}"
    )
    if ad.get("contact"):
        text += f"\n📞 <b>Связь:</b> {html.escape(ad['contact'])}"
    if hashtags:
        text += f"\n\n{hashtags}"
    return text


def message_link(chat_id: int | str, message_id: int) -> str | None:
    """Link to a message in a channel, if one can be built from the chat ID."""
    if isinstance(chat_id, str) and chat_id.startswith("@"):
        return f"https://t.me/{chat_id[1:]}/{message_id}"

    chat = str(chat_id)
    if chat.startswith("-100"):
        return f"https://t.me/c/{chat[4:]}/{message_id}"
    return None


async def with_retry(call: Callable[[], Awaitable[T]], attempts: int = 3) -> T:
    """Repeat a Bot API call after a flood-wait instead of losing the message."""
    for attempt in range(attempts):
        try:
            return await call()
        except TelegramRetryAfter as e:
            if attempt == attempts - 1:
                raise
            log.warning(f"[with_retry] Flood wait {e.retry_after}s")
            await asyncio.sleep(e.retry_after + 1)
    raise RuntimeError("unreachable")


async def send_ad(bot: Bot, chat_id: int | str, ad: dict) -> Message:
    """Send a post and return its first message."""
    return (await send_ad_messages(bot, chat_id, ad))[0]


async def send_ad_messages(bot: Bot, chat_id: int | str, ad: dict) -> list[Message]:
    """
    Send a post: an album, a single photo/video with a caption or a text message.

    :return: all sent messages (several for an album).
    """
    text = format_ad_text(ad)
    media = ad.get("media") or []

    if len(media) > 1:
        album = MediaGroupBuilder(caption=text)
        for media_type, file_id in media:
            album.add(type=media_type, media=file_id)
        return await with_retry(lambda: bot.send_media_group(chat_id=chat_id, media=album.build()))

    if media:
        media_type, file_id = media[0]
        if media_type == "video":
            return [await with_retry(lambda: bot.send_video(chat_id=chat_id, video=file_id, caption=text))]
        return [await with_retry(lambda: bot.send_photo(chat_id=chat_id, photo=file_id, caption=text))]

    return [await with_retry(lambda: bot.send_message(chat_id=chat_id, text=text))]


async def send_ads_to_group(
        bot: Bot,
        group_id: int,
        ad_ids: list[int],
        get_ad: Callable[[int], Awaitable[dict | None]],
        mark_sent: Callable[[int, int], Awaitable[None]],
        delay: float = GROUP_SEND_DELAY,
) -> tuple[int, str | None]:
    """
    Send posts to a group one by one, with a pause to stay within Telegram limits.

    :return: (how many were sent, error text if sending stopped early)
    """
    sent = 0

    for index, ad_id in enumerate(ad_ids):
        ad = await get_ad(ad_id)
        if not ad or ad["status"] != "active":
            continue

        if index:
            await asyncio.sleep(delay)

        try:
            await send_ad(bot, group_id, ad)
        except (TelegramForbiddenError, TelegramBadRequest) as e:
            log.warning(f"[send_ads_to_group] Stopped at ad {ad_id} in group {group_id}: {e}")
            return sent, str(e)

        await mark_sent(group_id, ad_id)
        sent += 1

    return sent, None
