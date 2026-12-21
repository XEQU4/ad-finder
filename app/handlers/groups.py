"""
The user's groups, where selections of posts are sent.

A group is added with "➕ Добавить группу" (or /addgroup): Telegram asks which group to add the bot to, and the group
is linked to whoever added it, if they are its admin. "🔄 Обновить" also links groups where the bot already is and the
user is an admin, and drops groups the bot was removed from. When the bot is removed from a group, the group is
unlinked and its owner in the bot is told.
"""
import contextlib
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import JOIN_TRANSITION, LEAVE_TRANSITION, ChatMemberUpdatedFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message

from app.db.filters import get_own_filter_group_ids
from app.db.groups import (
    forget_bot_group,
    get_group,
    get_unlinked_bot_groups,
    get_user_groups,
    link_group,
    migrate_group,
    remember_bot_group,
    set_group_enabled,
    set_group_title,
    unlink_group,
)
from app.db.users import is_auto, set_auto, upsert_user
from app.filters.command_filter import Command
from app.keyboards.callbacks import GroupCb, MenuCb
from app.keyboards.user_ikb import UserIKB, button, markup
from app.services.roles import max_groups
from app.utils.notify import send_to_user
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}
ADMIN_STATUSES = {"creator", "administrator"}


def link_payload(group_id: int) -> str:
    return f"g{group_id}"


async def link_button_markup(bot: Bot, group_id: int):
    """A button under a message in the group: an admin presses it and confirms in the private chat with the bot."""
    me = await bot.me()
    return markup([button("➕ Подключить группу", url=f"https://t.me/{me.username}?start={link_payload(group_id)}")])


async def ask_to_confirm_in_group(bot: Bot, group_id: int) -> None:
    with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
        await bot.send_message(
            group_id,
            "👋 Чтобы сюда приходили подборки объявлений, администратор группы должен нажать кнопку ниже "
            "и подтвердить в боте.",
            reply_markup=await link_button_markup(bot, group_id),
        )


async def link_from_start(message: Message, bot: Bot, payload: str) -> None:
    """/start g<group id>: the user pressed "➕ Подключить группу" in the group."""
    user = message.from_user
    try:
        group_id = int(payload.removeprefix("g"))
    except ValueError:
        return
    try:
        chat = await bot.get_chat(group_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        await message.answer("Бота нет в этой группе. Добавьте его кнопкой «➕ Добавить группу» в «📦 Мои группы».")
        return
    chat_title = getattr(chat, "title", None)
    title = chat_title or str(group_id)

    if not await is_group_admin(bot, group_id, user.id):
        await message.answer(
            f"Подключить группу «{html.escape(title)}» может только её администратор, а этот аккаунт им не является "
            "(или не состоит в группе). Откройте ссылку с аккаунта администратора."
        )
        return

    await remember_bot_group(group_id, chat_title, user.id)
    replaced = await _link(bot, user.id, group_id, chat_title)
    problem = await rights_problem(bot, group_id)
    text, keyboard = await groups_screen(
        bot, user.id, note=f"✅ Группа «{html.escape(title)}» подключена." + _replaced_note(replaced)
        + (f"\n⚠️ Но сейчас {problem}." if problem else ""),
    )
    await message.answer(text, reply_markup=keyboard)
    with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
        await bot.send_message(group_id, "✅ Группа подключена, сюда будут приходить подборки объявлений.")


async def add_group_url(bot: Bot) -> str:
    """Telegram's own "add to group" screen: it shows only groups where the user can add members."""
    me = await bot.me()
    # "admin=" makes Telegram offer to add the bot as an admin right away
    return f"https://t.me/{me.username}?startgroup=adfinder&admin=delete_messages+invite_users"


async def is_group_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Only admins may link a group: otherwise anyone could fill someone else's group with posts."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        return False
    return member.status in ADMIN_STATUSES


BOT_GONE = "бота нет в группе"


async def rights_problem(bot: Bot, chat_id: int) -> str | None:
    """:return: why the bot can't post in the group, or None if it can. BOT_GONE only when Telegram says so."""
    try:
        member = await bot.get_chat_member(chat_id, bot.id)
    except TelegramForbiddenError:  # the bot was removed or the group deleted
        return BOT_GONE
    except TelegramBadRequest as e:  # e.g. the old ID of a group that just became a supergroup
        log.warning(f"[rights_problem] Cannot check group {chat_id}: {e}")
        return "не удалось проверить группу, попробуйте позже"
    if member.status in {"left", "kicked"}:
        return BOT_GONE
    if member.status not in ADMIN_STATUSES:
        return "бот не администратор группы"
    return None


async def _link(bot: Bot, user_id: int, group_id: int, title: str | None) -> list[str]:
    """
    Link the group. A user over the group limit (admins have none) loses the oldest groups.

    :return: titles of the groups that were unlinked to make room.
    """
    replaced = []
    if limit := await max_groups(user_id):
        others = [g for g in await get_user_groups(user_id) if g["group_id"] != group_id]
        others.sort(key=lambda g: g["created_at"])
        for group in others[:max(0, len(others) - limit + 1)]:
            await unlink_group(group["group_id"], user_id)
            replaced.append(group["title"] or str(group["group_id"]))

    previous = await link_group(user_id, group_id, title)
    if previous:
        await send_to_user(
            bot,
            f"Группу «{html.escape(title or str(group_id))}» привязал к себе другой администратор, "
            "подборки туда теперь отправляет он.",
            previous,
        )
    return replaced


def _replaced_note(replaced: list[str]) -> str:
    if not replaced:
        return ""
    return (
        "\n\nПрежняя группа " + ", ".join(f"«{html.escape(t)}»" for t in replaced)
        + " отвязана: подборки можно получать только в одну группу."
    )


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_added_to_group(event: ChatMemberUpdated, bot: Bot) -> None:
    user = event.from_user
    title = event.chat.title or str(event.chat.id)
    await remember_bot_group(event.chat.id, event.chat.title, None if user.is_bot else user.id)

    # Added by an anonymous admin: Telegram sends the service account "Group" instead of the person
    if user.is_bot or not await is_group_admin(bot, event.chat.id, user.id):
        await ask_to_confirm_in_group(bot, event.chat.id)
        return

    await upsert_user(user.id, user.username, user.first_name)
    replaced = await _link(bot, user.id, event.chat.id, event.chat.title)
    log.info(f"[bot_added_to_group] Group {event.chat.id} linked to {user.id}")

    problem = await rights_problem(bot, event.chat.id)
    await send_to_user(
        bot,
        f"✅ Группа «{html.escape(title)}» добавлена в «📦 Мои группы»."
        + _replaced_note(replaced)
        + (f"\n\n⚠️ Но сейчас {problem}. Сделайте бота администратором группы и нажмите «🔄 Обновить»." if problem else ""),
        user.id,
    )


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=LEAVE_TRANSITION), F.chat.type.in_(GROUP_TYPES))
async def bot_removed_from_group(event: ChatMemberUpdated, bot: Bot) -> None:
    await forget_bot_group(event.chat.id)
    group = await get_group(event.chat.id)
    if not group:
        return

    await unlink_group(event.chat.id)
    await send_to_user(
        bot,
        f"Бота удалили из группы «{html.escape(group['title'] or str(group['group_id']))}», "
        "поэтому она убрана из «📦 Мои группы».",
        group["owner_telegram_id"],
    )


@router.message(Command("addgroup"), F.chat.type.in_(GROUP_TYPES))
async def add_group_in_group(message: Message, bot: Bot) -> None:
    """/addgroup written in the group itself: for groups where the bot was added before."""
    user = message.from_user
    title = message.chat.title or str(message.chat.id)
    await remember_bot_group(message.chat.id, message.chat.title, None)
    if user is None or user.is_bot or not await is_group_admin(bot, message.chat.id, user.id):
        # An anonymous admin writes as the group itself: they confirm with the button in the private chat
        await ask_to_confirm_in_group(bot, message.chat.id)
        return

    await upsert_user(user.id, user.username, user.first_name)
    replaced = await _link(bot, user.id, message.chat.id, message.chat.title)
    problem = await rights_problem(bot, message.chat.id)
    await message.reply(
        "✅ Группа добавлена, сюда будут приходить подборки."
        + (f"\n⚠️ Но сейчас {problem}." if problem else "")
    )
    await send_to_user(
        bot, f"✅ Группа «{html.escape(title)}» добавлена в «📦 Мои группы»." + _replaced_note(replaced), user.id,
    )


@router.message(F.migrate_to_chat_id)
async def group_migrated(message: Message) -> None:
    """A group turned into a supergroup and got a new ID."""
    await migrate_group(message.chat.id, message.migrate_to_chat_id)


@router.message(F.new_chat_title, F.chat.type.in_(GROUP_TYPES))
async def group_renamed(message: Message) -> None:
    await set_group_title(message.chat.id, message.new_chat_title)


'''------------------------------------------------ My groups ------------------------------------------------'''


async def groups_screen(bot: Bot, user_id: int, page: int = 0, note: str = "") -> tuple[str, object]:
    groups = await get_user_groups(user_id)
    url = await add_group_url(bot)
    auto = await is_auto(user_id)

    limit = await max_groups(user_id)
    if not groups:
        text = (
            "<b>📦 Мои группы</b>\n\n"
            "Групп пока нет. Нажмите «➕ Добавить группу» и выберите группу, где вы администратор. "
            "Если бот уже в группе, напишите в ней /addgroup."
        )
    elif limit == 1:
        group = groups[0]
        text = (
            f"<b>📦 Моя группа: «{html.escape(group['title'] or str(group['group_id']))}»</b>\n\n"
            "Вкл / Выкл: получает ли группа подборки.\n"
            "🎯 Фильтр: какие объявления присылать.\n"
            "🔔 Автоподборка присылает новые подходящие объявления сразу после публикации.\n\n"
            "Группа может быть только одна: если добавить бота в другую, она заменит эту."
        )
    else:
        enabled = sum(group["is_enabled"] for group in groups)
        text = (
            f"<b>📦 Мои группы: {len(groups)}</b>, включено {enabled}\n\n"
            "Вкл / Выкл: получает ли группа подборки.\n"
            "🎯 Фильтр: какие объявления присылать в группу. «Дефолт» значит, что работает "
            "🌐 дефолтный фильтр, «Свой» значит, что у группы он свой.\n"
            "🔔 Автоподборка: новые подходящие объявления приходят сразу после публикации."
        )
    text += "\n\n⚠️ Бот должен быть <b>администратором</b> группы."
    if note:
        text += f"\n\n{note}"
    return text, UserIKB.groups(groups, page, await get_own_filter_group_ids(user_id), auto, url)


@router.callback_query(MenuCb.filter(F.action == "groups"), F.message.chat.type == ChatType.PRIVATE)
async def groups_menu(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await edit_text(query, *await groups_screen(bot, query.from_user.id))


@router.message(Command("addgroup"), F.chat.type == ChatType.PRIVATE)
async def add_group_command(message: Message, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    text, keyboard = await groups_screen(bot, message.from_user.id)
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(GroupCb.filter(F.action == "page"), F.message.chat.type == ChatType.PRIVATE)
async def groups_page(query: CallbackQuery, callback_data: GroupCb, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await edit_text(query, *await groups_screen(bot, query.from_user.id, callback_data.page))


@router.callback_query(GroupCb.filter(F.action == "toggle"), F.message.chat.type == ChatType.PRIVATE)
async def toggle_group(query: CallbackQuery, callback_data: GroupCb, bot: Bot) -> None:
    group = await get_group(callback_data.group_id)
    if not group or group["owner_telegram_id"] != query.from_user.id:
        await query.answer("Этой группы уже нет в списке", show_alert=True)
    else:
        await set_group_enabled(group["group_id"], query.from_user.id, not group["is_enabled"])
        await query.answer("Группа выключена" if group["is_enabled"] else "Группа включена")
    await edit_text(query, *await groups_screen(bot, query.from_user.id, callback_data.page))


@router.callback_query(GroupCb.filter(F.action == "auto"), F.message.chat.type == ChatType.PRIVATE)
async def toggle_auto(query: CallbackQuery, callback_data: GroupCb, bot: Bot) -> None:
    user = query.from_user
    await upsert_user(user.id, user.username, user.first_name)
    auto = not await is_auto(user.id)
    await set_auto(user.id, auto)
    await query.answer(
        "Автоподборка включена: новые подходящие объявления будут приходить в включённые группы"
        if auto else "Автоподборка выключена",
        show_alert=auto,
    )
    await edit_text(query, *await groups_screen(bot, user.id, callback_data.page))


@router.callback_query(GroupCb.filter(F.action == "refresh"), F.message.chat.type == ChatType.PRIVATE)
async def refresh_groups(query: CallbackQuery, callback_data: GroupCb, bot: Bot) -> None:
    user = query.from_user
    await query.answer("Проверяю группы…")
    await upsert_user(user.id, user.username, user.first_name)

    found, removed, problems, replaced = [], [], [], []
    limit = await max_groups(user.id)
    # A user with a group keeps it: a new group is added with "➕ Добавить группу"
    if not limit or len(await get_user_groups(user.id)) < limit:
        for group in await get_unlinked_bot_groups():
            if limit and len(found) >= limit:
                break
            if await is_group_admin(bot, group["group_id"], user.id):
                replaced += await _link(bot, user.id, group["group_id"], group["title"])
                found.append(group["title"] or str(group["group_id"]))

    for group in await get_user_groups(user.id):
        title = group["title"] or str(group["group_id"])
        problem = await rights_problem(bot, group["group_id"])
        if problem == BOT_GONE:
            await unlink_group(group["group_id"], user.id)
            await forget_bot_group(group["group_id"])
            removed.append(title)
        elif problem:
            problems.append(f"«{html.escape(title)}»: {problem}")

    notes = []
    if found:
        notes.append("✅ Добавлены: " + ", ".join(f"«{html.escape(t)}»" for t in found))
    if removed:
        notes.append("🗑 Убраны, бота там больше нет: " + ", ".join(f"«{html.escape(t)}»" for t in removed))
    if problems:
        notes.append("⚠️ Нет прав:\n" + "\n".join(problems))
    note = "\n\n".join(notes) or (
        "Новых групп, где вы администратор, не найдено. Если группа не появилась, напишите в ней /addgroup "
        "и нажмите кнопку под ответом бота."
    )
    await edit_text(query, *await groups_screen(bot, user.id, callback_data.page, note))


@router.callback_query(GroupCb.filter(F.action.in_({"card", "unlink"})), F.message.chat.type == ChatType.PRIVATE)
async def group_card(query: CallbackQuery, callback_data: GroupCb, bot: Bot) -> None:
    group = await get_group(callback_data.group_id)
    if not group or group["owner_telegram_id"] != query.from_user.id:
        await query.answer("Этой группы уже нет в списке", show_alert=True)
        await edit_text(query, *await groups_screen(bot, query.from_user.id, callback_data.page))
        return

    problem = await rights_problem(bot, group["group_id"])
    await edit_text(
        query,
        f"<b>📦 {html.escape(group['title'] or str(group['group_id']))}</b>\n\n"
        f"Подборки: {'включены' if group['is_enabled'] else 'выключены'}\n"
        f"Права бота: {problem or 'всё в порядке'}"
        + ("\n\nНажмите «Точно отвязать?» ещё раз: бот выйдет из группы." if callback_data.action == "unlink" else ""),
        UserIKB.group_card(group, callback_data.page, confirm_unlink=callback_data.action == "unlink"),
    )


@router.callback_query(GroupCb.filter(F.action == "unlink_ok"), F.message.chat.type == ChatType.PRIVATE)
async def unlink(query: CallbackQuery, callback_data: GroupCb, bot: Bot) -> None:
    if await unlink_group(callback_data.group_id, query.from_user.id):
        await forget_bot_group(callback_data.group_id)
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            await bot.leave_chat(callback_data.group_id)
        await query.answer("Группа отвязана, бот из неё вышел", show_alert=True)
    await edit_text(query, *await groups_screen(bot, query.from_user.id, callback_data.page))
