from typing import Union
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.dispatcher import bot


class IsOwner(Filter):
    """Checking if a user is an owner."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        return query_or_message.from_user.id == config.OWNER


class IsOwnerOrAdmin(Filter):
    """Checking if a user is an administrator or owner."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        m = query_or_message if isinstance(query_or_message, Message) else query_or_message.message

        if m.chat.type != 'private':
            return False

        return query_or_message.from_user.id in config.ADMINS or query_or_message.from_user.id == config.OWNER


class IsAdmin(Filter):
    """Checking if a user is an administrator."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        m = query_or_message if isinstance(query_or_message, Message) else query_or_message.message

        if m.chat.type != 'private':
            return False

        return query_or_message.from_user.id in config.ADMINS


class IsGroup(Filter):
    """Group chat, bot has delete/restrict permissions, user is not admin/owner."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        m = query_or_message if isinstance(query_or_message, Message) else query_or_message.message

        if m.chat.type not in ("group", "supergroup"):
            return False

        if m.chat.id not in config.GROUPS:
            return False

        me = await bot.get_me()
        bot_member = await bot.get_chat_member(m.chat.id, me.id)

        if bot_member.status not in ("administrator", "creator"):
            return False

        if not (bot_member.can_delete_messages and bot_member.can_restrict_members):
            return False

        if m.from_user.id in config.ADMINS:
            return False

        return True
