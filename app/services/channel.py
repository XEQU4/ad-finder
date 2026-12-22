"""The channel posts are published to: CHANNEL from .env until the owner chooses another one in the bot."""
import logging
import re

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import ChatFullInfo, ChatMemberAdministrator, ChatMemberOwner

from app.config import config, normalize_chat_id
from app.db.settings import get_setting, set_setting

log = logging.getLogger(__name__)

SETTING = "channel"
_NAME = r"[A-Za-z][A-Za-z0-9_]{3,31}"
_PRIVATE_LINK = re.compile(r"(?:https?://)?t\.me/c/(\d+)(?:/\d+)*/?", re.IGNORECASE)
_PUBLIC = re.compile(rf"(?:@|(?:https?://)?t\.me/(?:s/)?)({_NAME})(?:/\d+)?/?(?:\?\S*)?", re.IGNORECASE)


class ChannelError(Exception):
    """The channel can't be used; the text is shown to the owner."""


async def load_channel() -> None:
    saved = await get_setting(SETTING)
    if saved:
        config.CHANNEL = int(saved)
    log.info(f"[channel] Posts are published to {config.CHANNEL}")


def parse_channel(text: str) -> int | str | None:
    """@username, a link to the channel or to its post, or an ID."""
    text = text.strip()
    if match := _PRIVATE_LINK.fullmatch(text):
        return int(f"-100{match[1]}")
    if match := _PUBLIC.fullmatch(text):
        return f"@{match[1]}"
    if re.fullmatch(r"-?\d{5,20}", text, re.ASCII):
        return normalize_chat_id(text)
    return None


async def check_channel(bot: Bot, chat_id: int | str) -> ChatFullInfo:
    """
    :raises ChannelError: the bot can't publish there.
    """
    try:
        chat = await bot.get_chat(chat_id)
        if chat.type != ChatType.CHANNEL:
            raise ChannelError("Это не канал. Нужен именно канал, не группа и не чат.")
        member = await bot.get_chat_member(chat.id, bot.id)
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.info(f"[channel] {chat_id} is not available: {e}")
        raise ChannelError("Не вижу такой канал. Проверьте адрес и добавьте бота в канал администратором.") from e

    can_post = isinstance(member, ChatMemberOwner) or (
        isinstance(member, ChatMemberAdministrator) and member.can_post_messages
    )
    if not can_post:
        raise ChannelError("Бот не может публиковать в этом канале. Сделайте его администратором с правом публикации.")
    return chat


async def change_channel(bot: Bot, chat_id: int | str) -> ChatFullInfo:
    """
    Check the channel and publish there from now on, also after a restart.

    :raises ChannelError: the bot can't publish there, the old channel stays.
    """
    chat = await check_channel(bot, chat_id)
    await set_setting(SETTING, str(chat.id))
    log.info(f"[channel] Changed: {config.CHANNEL} -> {chat.id}")
    config.CHANNEL = chat.id
    return chat
