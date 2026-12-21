from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from app.services.roles import is_admin, is_owner


class IsOwner(Filter):
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        return is_owner(event.from_user.id)


class IsAdmin(Filter):
    """The owner and the admins."""

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        return await is_admin(event.from_user.id)
