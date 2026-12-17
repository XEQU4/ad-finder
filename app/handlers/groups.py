"""
The user's group for filtered posts. One group per user. Two ways to link it:
- add the bot to the group: whoever added it becomes the group's owner in the bot;
- pick the group with the "📎 Выбрать группу" button in the bot. This one also works when the bot was added
  by an anonymous admin, because then Telegram does not tell who added it.
"""
import contextlib
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message, ReplyKeyboardRemove

from app.db.groups import get_group, get_user_group, link_group, migrate_group, unlink_group
from app.db.users import upsert_user
from app.keyboards.callbacks import GroupCb, MenuCb
from app.keyboards.user_ikb import UserIKB
from app.keyboards.user_rkb import CANCEL_TEXT, CHOOSE_GROUP_REQUEST_ID, UserRKB
from app.utils.notify import send_to_user
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}
ADMIN_STATUSES = {"creator", "administrator"}


async def is_group_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    """
    Only admins may link a group. In many groups regular members can add bots too, and without this check
    anyone could take someone else's group and fill it with posts.
    """
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        return False
    return member.status in ADMIN_STATUSES


async def link_and_notify(bot: Bot, user_id: int, group_id: int, title: str | None) -> None:
    """Link the group; if it belonged to another user, tell them it moved."""
    previous = await get_group(group_id)
    await link_group(user_id, group_id, title)
    if previous and previous["owner_telegram_id"] != user_id:
        await send_to_user(
            bot,
            f"Группу «{html.escape(title or str(group_id))}» привязал к себе другой администратор — "
            "подборки теперь будет отправлять он.",
            previous["owner_telegram_id"],
        )


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    user = event.from_user
    title = event.chat.title or str(event.chat.id)

    # Added by an anonymous admin: Telegram sends the service account "Group" instead of the person
    if user.is_bot:
        me = await bot.me()
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.send_message(
                event.chat.id,
                "👋 Меня добавили от имени группы, поэтому не знаю, к кому её привязать.\n\n"
                f"Откройте @{me.username} → «📦 Моя группа для подборок» → «📎 Выбрать группу» "
                "и выберите эту группу.",
            )
        return

    if not await is_group_admin(bot, event.chat.id, user.id):
        me = await bot.me()
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.send_message(
                event.chat.id,
                "👋 Привязать группу к подборкам может только её администратор: "
                f"пусть он откроет @{me.username} → «📦 Моя группа для подборок» → «📎 Выбрать группу».",
            )
        return

    await upsert_user(user.id, user.username, user.first_name)
    await link_and_notify(bot, user.id, event.chat.id, event.chat.title)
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
    await query.message.answer(
        "Если бот уже в группе, нажмите «📎 Выбрать группу» внизу и выберите её из списка.",
        reply_markup=UserRKB.choose_group(),
    )


@router.message(F.chat_shared.request_id == CHOOSE_GROUP_REQUEST_ID, F.chat.type == ChatType.PRIVATE)
async def group_chosen(message: Message, bot: Bot) -> None:
    shared = message.chat_shared
    user = message.from_user
    title = shared.title or str(shared.chat_id)

    try:
        member = await bot.get_chat_member(shared.chat_id, bot.id)
    except (TelegramBadRequest, TelegramForbiddenError):
        member = None
    if member is None or member.status in {"left", "kicked"}:
        await message.answer(
            "Бота нет в этой группе — сначала добавьте его туда.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    if not await is_group_admin(bot, shared.chat_id, user.id):
        await message.answer(
            "Привязать группу может только её администратор.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    await upsert_user(user.id, user.username, user.first_name)
    await link_and_notify(bot, user.id, shared.chat_id, shared.title)
    log.info(f"[group_chosen] Group {shared.chat_id} linked to {user.id}")

    await message.answer(
        f"✅ Группа «{html.escape(title)}» привязана. Подборки объявлений будут приходить туда.",
        reply_markup=ReplyKeyboardRemove(),
    )
    await message.answer("🏠 Главное меню — /menu", reply_markup=UserIKB.back_to_menu())


@router.message(F.text == CANCEL_TEXT, F.chat.type == ChatType.PRIVATE)
async def choose_group_cancel(message: Message) -> None:
    await message.answer("Хорошо, группу не меняем.", reply_markup=ReplyKeyboardRemove())
    await message.answer("🏠 Главное меню — /menu", reply_markup=UserIKB.back_to_menu())


@router.callback_query(GroupCb.filter(F.action == "unlink"), F.message.chat.type == ChatType.PRIVATE)
async def unlink(query: CallbackQuery, bot: Bot) -> None:
    group = await get_user_group(query.from_user.id)
    if group:
        await unlink_group(group["group_id"])
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.leave_chat(group["group_id"])
        await query.answer("Группа отвязана, бот из неё вышел.", show_alert=True)

    await group_menu(query, bot)
