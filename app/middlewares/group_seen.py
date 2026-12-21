"""Remembers groups the bot is in when anything happens there, so "🔄 Обновить" finds groups added long ago."""
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message

from app.db.groups import remember_bot_group

_seen: set[int] = set()


class GroupSeenMiddleware(BaseMiddleware):
    async def __call__(
            self,
            handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
            event: Message,
            data: dict[str, Any],
    ) -> Any:
        chat = event.chat
        if chat.type in ("group", "supergroup") and chat.id not in _seen:
            _seen.add(chat.id)
            await remember_bot_group(chat.id, chat.title, None)
        return await handler(event, data)
