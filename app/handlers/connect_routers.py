from aiogram import Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

from app.handlers import ad_create, ad_filter, common, groups, my_ads
from app.handlers.owner import categories

fallback_router = Router()


@fallback_router.message(F.chat.type == ChatType.PRIVATE)
async def unknown_message(message: Message) -> None:
    await message.answer("Не понял сообщение. Откройте /menu, чтобы выбрать действие.")


async def connect_routers(dp: Dispatcher) -> None:
    """
    Include all routers into the dispatcher.

    :param dp: The Dispatcher instance to register handlers to.
    """
    # Commands, main menu and cancel
    dp.include_router(common.router)

    # Owner
    dp.include_router(categories.router)

    # Users
    dp.include_router(ad_create.router)
    dp.include_router(my_ads.router)
    dp.include_router(groups.router)
    dp.include_router(ad_filter.router)

    # Anything not handled above (must be the last one)
    dp.include_router(fallback_router)
