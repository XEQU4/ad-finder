from aiogram import Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.types import Message

from app.handlers import ad_create, ad_filter, common, groups, logs, my_posts, payments
from app.handlers.owner import admins, categories, channel, transfer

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

    # /logs works in the middle of any dialog
    dp.include_router(logs.router)

    # Payments: before the dialogs, which would take the payment message for an answer
    dp.include_router(payments.router)

    # Owner and admins
    dp.include_router(admins.router)
    dp.include_router(categories.router)
    dp.include_router(channel.router)
    dp.include_router(transfer.router)

    # Users
    dp.include_router(ad_create.router)
    dp.include_router(my_posts.router)
    dp.include_router(groups.router)
    dp.include_router(ad_filter.router)

    # Anything not handled above (must be the last one)
    dp.include_router(fallback_router)
