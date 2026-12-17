"""
The user's group for filtered posts. A group is linked by adding the bot to it:
whoever added the bot becomes its owner in the bot. One group per user.
"""
import contextlib
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message

from app.db.groups import get_group, get_user_group, link_group, migrate_group, unlink_group
from app.db.users import upsert_user
from app.keyboards.callbacks import GroupCb, MenuCb
from app.keyboards.user_ikb import UserIKB
from app.utils.notify import send_to_user
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    user = event.from_user
    title = event.chat.title or str(event.chat.id)

    await upsert_user(user.id, user.username, user.first_name)
    await link_group(user.id, event.chat.id, event.chat.title)
    log.info(f"[bot_added_to_group] Group {event.chat.id} linked to {user.id}")

    await send_to_user(
        bot,
        f"✅ Группа «{html.escape(title)}» привязана. Подборки объявлений будут приходить туда.\n\n"
        "Откройте /menu → «🔎 Подборка в мою группу».",
        user.id,
    )
    with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
        await bot.send_message(
            event.chat.id,
            f"👋 Сюда будут приходить подборки объявлений, которые {html.escape(user.full_name)} "
            "выберет в боте.",
        )


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=LEAVE_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_removed_from_group(event: ChatMemberUpdated, bot: Bot) -> None:
    group = await get_group(event.chat.id)
    if not group:
        return

    await unlink_group(event.chat.id)
    await send_to_user(
        bot,
        f"Бота удалили из группы «{html.escape(group['title'] or str(group['group_id']))}» — она отвязана.",
        group["owner_telegram_id"],
    )


@router.message(F.migrate_to_chat_id)
async def group_migrated(message: Message) -> None:
    """A group turned into a supergroup and got a new ID."""
    await migrate_group(message.chat.id, message.migrate_to_chat_id)


@router.callback_query(MenuCb.filter(F.action == "group"), F.message.chat.type == ChatType.PRIVATE)
async def group_menu(query: CallbackQuery, bot: Bot) -> None:
    me = await bot.me()
    add_url = f"https://t.me/{me.username}?startgroup=adfinder"
    group = await get_user_group(query.from_user.id)

    if group:
        text = (
            f"<b>📦 Ваша группа: «{html.escape(group['title'] or str(group['group_id']))}»</b>\n\n"
            "Сюда приходят подборки. Чтобы получать их в другую группу, добавьте бота туда — "
            "эта группа отвяжется."
        )
    else:
        text = (
            "<b>📦 Группа для подборок</b>\n\n"
            "Создайте группу в Telegram и добавьте в неё бота кнопкой ниже — "
            "группа привяжется к вам автоматически. Потом откройте «🔎 Подборка в мою группу»."
        )

    await edit_text(query, text, UserIKB.group_menu(add_url, linked=bool(group)), "group_menu")


@router.callback_query(GroupCb.filter(F.action == "unlink"), F.message.chat.type == ChatType.PRIVATE)
async def unlink(query: CallbackQuery, bot: Bot) -> None:
    group = await get_user_group(query.from_user.id)
    if group:
        await unlink_group(group["group_id"])
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.leave_chat(group["group_id"])
        await query.answer("Группа отвязана, бот из неё вышел.", show_alert=True)

    await group_menu(query, bot)
