from aiogram import Dispatcher

from app.handlers import delete_messages
from app.handlers.admin import admin_basics_handling, common, add_ban_message
from app.handlers.admin.callback_groups import clb_groups, group_add, group_del
from app.handlers.admin.callback_messages import clb_messages, message_del
from app.handlers.admin.callback_regexes import clb_regexes
from app.handlers.admin.callback_users import clb_users, user_add, user_del
from app.handlers.admin.commands import cmd_messages, cmd_users
from app.handlers.admin.owner import owner_basics_handling
from app.handlers.admin.owner.callback_admins import admin_add, admin_del, clb_admins


async def connect_routers(dp: Dispatcher) -> None:
    """
    Include all routers into the dispatcher.

    :param dp: The Dispatcher instance to register handlers to.
    """

    # Common routers
    dp.include_router(common.router)

    dp.include_router(clb_users.router)
    dp.include_router(user_add.router)
    dp.include_router(user_del.router)

    dp.include_router(clb_messages.router)
    dp.include_router(message_del.router)

    dp.include_router(clb_regexes.router)

    dp.include_router(clb_groups.router)
    dp.include_router(group_add.router)
    dp.include_router(group_del.router)

    dp.include_router(cmd_messages.router)
    dp.include_router(cmd_users.router)

    # Owner routers
    dp.include_router(owner_basics_handling.router)

    dp.include_router(clb_admins.router)
    dp.include_router(admin_add.router)
    dp.include_router(admin_del.router)

    # Admin routers
    dp.include_router(admin_basics_handling.router)

    # Group routers
    dp.include_router(delete_messages.router)

    # Ban Messages
    dp.include_router(add_ban_message.router)
