from typing import Union

from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from app.config import config


class IsOwner(Filter):
    """Checking if a user is an owner."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        return query_or_message.from_user.id == config.OWNER


class IsUser(Filter):
    """Checking if a user is not the owner."""

    def __init__(self) -> None:
        pass

    async def __call__(self, query_or_message: Union[Message, CallbackQuery]) -> bool:
        return query_or_message.from_user.id != config.OWNER
