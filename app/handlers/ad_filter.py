"""
Sending a selection of posts to the user's group: category -> tags -> price range.
"""
import asyncio
import contextlib
import html
import logging
import math

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.ads import find_ads_for_group, get_ad, mark_sent
from app.db.categories import get_active_categories, get_category
from app.db.groups import get_user_group
from app.db.tags import get_tags, get_tags_by_category
from app.keyboards.callbacks import CategoryCb, MenuCb, PageCb, StepCb, TagCb
from app.keyboards.user_ikb import UserIKB
from app.scheduler.ad_filter import filter_cooldown_until, reset_filter_cooldown, start_filter_cooldown
from app.services.posts import GROUP_SEND_DELAY, send_ads_to_group
from app.utils.fsm import AdFilter
from app.utils.notify import send_to_user
from app.utils.parsing import format_dt, format_price_range, parse_price_range
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

# Deliveries run in the background; keep references so the tasks are not garbage-collected
_deliveries: set[asyncio.Task] = set()


# Users whose filtering request is being handled right now
_running: set[int] = set()


def _has_cooldown(user_id: int) -> bool:
    # The owner is not limited, so they can test the bot
    return user_id != config.OWNER


def _hashtags(names: list[str]) -> str:
    return " ".join(f"#{name}" for name in names) or "любые"


@router.callback_query(MenuCb.filter(F.action == "filter"))
async def filter_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    user_id = query.from_user.id

    group = await get_user_group(user_id)
    if not group:
        await edit_text(
            query,
            "Сначала привяжите группу, куда присылать подборку: «📦 Моя группа для подборок».",
            UserIKB.back_to_menu(),
            "filter_start",
        )
        return

    if _has_cooldown(user_id) and (until := filter_cooldown_until(user_id)):
        await edit_text(
            query,
            f"⏳ Следующая подборка будет доступна {format_dt(until, config.TIMEZONE)}.",
            UserIKB.back_to_menu(),
            "filter_start",
        )
        return

    categories = await get_active_categories()
    if not categories:
        await edit_text(query, "Пока нет ни одной категории.", UserIKB.back_to_menu(), "filter_start")
        return

    await state.set_state(AdFilter.wait_category)
    await state.update_data(group_id=group["group_id"], group_title=group["title"] or str(group["group_id"]))
    await edit_text(
        query,
        f"<b>🔎 Подборка в «{html.escape(group['title'] or str(group['group_id']))}»</b>\n\n"
        "Шаг 1 из 3. Выберите категорию:",
        UserIKB.categories(categories, "flt"),
        "filter_start",
    )


@router.callback_query(AdFilter.wait_category, PageCb.filter(F.target == "flt_cat"))
async def categories_page(query: CallbackQuery, callback_data: PageCb) -> None:
    categories = await get_active_categories()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=UserIKB.categories(categories, "flt", callback_data.page))
    await query.answer()


@router.callback_query(AdFilter.wait_category, CategoryCb.filter(F.flow == "flt"))
async def choose_category(query: CallbackQuery, callback_data: CategoryCb, state: FSMContext) -> None:
    category = await get_category(callback_data.category_id)
    if not category or not category["is_active"]:
        await query.answer("Эта категория сейчас недоступна", show_alert=True)
        return

    await state.update_data(category_id=category["id"], category_name=category["name"], tags={})
    await state.set_state(AdFilter.wait_tags)
    await show_tags(query, state)


async def show_tags(query: CallbackQuery, state: FSMContext, page: int = 0) -> None:
    data = await state.get_data()
    tags = await get_tags_by_category(data["category_id"])
    chosen: dict[str, str] = data.get("tags", {})

    text = (
        f"<b>🔎 {html.escape(data['category_name'])}</b>\n\n"
        "Шаг 2 из 3. Выберите теги — придут объявления, у которых есть <b>все</b> выбранные теги. "
        "Без тегов придут все объявления категории.\n\n"
        f"Выбрано: {_hashtags(list(chosen.values()))}"
    )
    if not tags:
        text += "\n\nВ этой категории пока нет тегов."

    await edit_text(query, text, UserIKB.tags(tags, {int(k) for k in chosen}, "flt", page), "filter_tags")


@router.callback_query(AdFilter.wait_tags, PageCb.filter(F.target == "flt_tags"))
async def tags_page(query: CallbackQuery, callback_data: PageCb, state: FSMContext) -> None:
    await show_tags(query, state, callback_data.page)


@router.callback_query(AdFilter.wait_tags, TagCb.filter(F.flow == "flt"))
async def toggle_tag(query: CallbackQuery, callback_data: TagCb, state: FSMContext) -> None:
    data = await state.get_data()
    chosen: dict[str, str] = data.get("tags", {})
    key = str(callback_data.tag_id)

    if key in chosen:
        del chosen[key]
    else:
        if len(chosen) >= config.MAX_TAGS:
            await query.answer(f"Можно выбрать не больше {config.MAX_TAGS} тегов", show_alert=True)
            return
        tags = await get_tags([callback_data.tag_id])
        if not tags or tags[0]["category_id"] != data["category_id"]:
            await query.answer("Этот тег недоступен", show_alert=True)
            return
        chosen[key] = tags[0]["name"]

    await state.update_data(tags=chosen)
    await show_tags(query, state, callback_data.page)


@router.callback_query(AdFilter.wait_tags, StepCb.filter(F.step == "flt_tags_done"))
async def tags_done(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdFilter.wait_price)
    await edit_text(
        query,
        "Шаг 3 из 3. Напишите диапазон цены, например:\n"
        "<code>100000-500000</code>, <code>до 1000000</code> или <code>от 50000</code>.\n\n"
        "Или нажмите «Любая цена».",
        UserIKB.filter_price(),
        "filter_tags_done",
    )


@router.callback_query(AdFilter.wait_price, StepCb.filter(F.step == "flt_any_price"))
async def any_price(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await run_filter(query, state, bot, None, None)


@router.message(AdFilter.wait_price, F.text)
async def price_range(message: Message, state: FSMContext, bot: Bot) -> None:
    parsed = parse_price_range(message.text)
    if parsed is None:
        await message.answer(
            "Не понял диапазон. Примеры: <code>100000-500000</code>, <code>до 1000000</code>, "
            "<code>от 50000</code>.",
            reply_markup=UserIKB.filter_price(),
        )
        return

    await run_filter(message, state, bot, *parsed)


async def run_filter(
        event: Message | CallbackQuery,
        state: FSMContext,
        bot: Bot,
        min_price: int | None,
        max_price: int | None,
) -> None:
    user_id = event.from_user.id
    if user_id in _running:  # a double tap: the first press is already handling it
        return
    _running.add(user_id)
    try:
        await _run_filter(event, state, bot, min_price, max_price)
    finally:
        _running.discard(user_id)


async def _run_filter(
        event: Message | CallbackQuery,
        state: FSMContext,
        bot: Bot,
        min_price: int | None,
        max_price: int | None,
) -> None:
    data = await state.get_data()
    if "group_id" not in data:  # the state was already used by an earlier press
        return
    await state.clear()
    user_id = event.from_user.id

    group = await get_user_group(user_id)
    if not group or group["group_id"] != data["group_id"]:
        await edit_text(event, "Группа изменилась — начните подборку заново.", UserIKB.back_to_menu())
        return

    if _has_cooldown(user_id) and (until := filter_cooldown_until(user_id)):
        await edit_text(
            event,
            f"⏳ Следующая подборка будет доступна {format_dt(until, config.TIMEZONE)}.",
            UserIKB.back_to_menu(),
        )
        return

    tags: dict[str, str] = data.get("tags", {})
    summary = (
        f"📂 {html.escape(data['category_name'])}\n"
        f"🏷 {_hashtags(list(tags.values()))}\n"
        f"💰 {format_price_range(min_price, max_price)}"
    )

    ad_ids = await find_ads_for_group(
        group_id=group["group_id"],
        category_id=data["category_id"],
        tag_ids=[int(tag_id) for tag_id in tags],
        min_price=min_price,
        max_price=max_price,
        limit=config.FILTER_LIMIT,
    )

    if not ad_ids:
        await edit_text(
            event,
            f"🤷 Новых объявлений по фильтру нет.\n\n{summary}\n\n"
            "Попробуйте убрать часть тегов или расширить цену. Подборка не засчитана.",
            UserIKB.back_to_menu(),
        )
        return

    if _has_cooldown(user_id):
        start_filter_cooldown(user_id)

    minutes = max(1, math.ceil(len(ad_ids) * GROUP_SEND_DELAY / 60))
    await edit_text(
        event,
        f"📤 Отправляю {len(ad_ids)} объявл. в «{html.escape(data['group_title'])}» — это займёт до {minutes} мин.\n\n"
        f"{summary}",
        UserIKB.back_to_menu(),
    )

    task = asyncio.create_task(deliver(bot, user_id, group["group_id"], data["group_title"], ad_ids))
    _deliveries.add(task)
    task.add_done_callback(_deliveries.discard)


async def deliver(bot: Bot, user_id: int, group_id: int, group_title: str, ad_ids: list[int]) -> None:
    try:
        sent, error = await send_ads_to_group(bot, group_id, ad_ids, get_ad, mark_sent)
    except Exception:
        log.exception(f"[deliver] Delivery to group {group_id} failed")
        sent, error = 0, "внутренняя ошибка"

    title = html.escape(group_title)
    if error is None:
        await send_to_user(bot, f"✅ Подборка отправлена в «{title}»: {sent} объявл.", user_id)
        return

    if sent == 0:
        reset_filter_cooldown(user_id)
    await send_to_user(
        bot,
        f"⚠️ В «{title}» отправлено {sent} из {len(ad_ids)} объявл.: бот не может писать в группу.\n"
        "Проверьте, что бот есть в группе и ему разрешено отправлять сообщения."
        + ("\n\nПодборка не засчитана — можно повторить." if sent == 0 else ""),
        user_id,
    )
