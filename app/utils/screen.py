"""Clean-up of old bot messages, so the chat doesn't fill with stale buttons."""
import contextlib

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.redis.functions import take_screen


async def clear_screen(bot: Bot, user_id: int, keep: int | None = None) -> None:
    """Delete the remembered messages of the previous screen (except `keep`, the one being edited)."""
    ids = [message_id for message_id in await take_screen(user_id) if message_id != keep]
    if ids:
        with contextlib.suppress(TelegramAPIError):
            await bot.delete_messages(user_id, ids)
