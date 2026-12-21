"""
Filters and selections.

Filter: category, tags (a post must have all of them) and a price range. Every user has a common filter, and any
group can have its own one, which replaces the common filter only in that group.

Selection: the user picks groups (enabled ones are picked already) and sends there fresh matching posts, by the
groups' filters or by a filter set right now. Posts already sent to a group are not sent there again.
"""
import asyncio
import html
import logging
import math
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.ads import find_ads_for_group, get_ad, mark_sent
from app.db.categories import get_active_categories, get_category
from app.db.filters import delete_filter, get_effective_filter, get_filter, save_filter
from app.db.groups import get_group, get_user_groups
from app.db.tags import get_tags, get_tags_by_category
from app.db.users import upsert_user
from app.handlers.groups import add_group_url
from app.keyboards.callbacks import CategoryCb, FilterCb, MenuCb, PageCb, SelCb, StepCb, TagCb
from app.keyboards.user_ikb import UserIKB, button, markup
from app.redis.functions import cooldown_until, reset_cooldown, start_cooldown
from app.services.posts import GROUP_SEND_DELAY, send_ads_to_group
from app.services.roles import is_owner
from app.utils.fsm import FilterEdit, Select
from app.utils.notify import send_to_user
from app.utils.parsing import format_dt, format_price_range, parse_price_range
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

# Selections being sent right now: keeps the tasks alive and stops a double tap from starting a second one
_running: set[int] = set()
_tasks: set[asyncio.Task] = set()


def _hashtags(names: list[str]) -> str:
    return " ".join(f"#{name}" for name in names) or "любые"


def describe(flt: dict) -> str:
    return (
        f"📂 {html.escape(flt['category_name'])}\n"
        f"🏷 {_hashtags(flt['tags'])}\n"
        f"💰 {format_price_range(flt['min_price'], flt['max_price'])}"
    )


def _title(group: dict) -> str:
    return html.escape(group["title"] or str(group["group_id"]))


'''------------------------------------------------ Filter card ------------------------------------------------'''


async def filter_screen(user_id: int, group_id: int) -> tuple[str, object]:
    common = await get_filter(user_id, None)
    if not group_id:
        text = "<b>🌐 Дефолтный фильтр</b>\nРаботает во всех группах, у которых нет своего.\n\n" + (
            describe(common) if common else "Пока не задан: подборки и автоподборка не знают, что присылать."
        )
        return text, UserIKB.filter_card(0, False)

    group = await get_group(group_id)
    own = await get_filter(user_id, group_id)
    text = f"<b>🎯 Фильтр группы «{_title(group)}»</b>\n\n"
    if own:
        text += "Свой фильтр:\n" + describe(own)
    elif common:
        text += "Своего фильтра нет, работает дефолтный:\n" + describe(common)
    else:
        text += "Фильтр не задан: ни своего, ни дефолтного."
    return text, UserIKB.filter_card(group_id, bool(own))


async def _own_group(query: CallbackQuery, group_id: int) -> bool:
    if not group_id:
        return True
    group = await get_group(group_id)
    if group and group["owner_telegram_id"] == query.from_user.id:
        return True
    await query.answer("Этой группы уже нет в списке", show_alert=True)
    return False


@router.callback_query(FilterCb.filter(F.action == "show"))
async def show_filter(query: CallbackQuery, callback_data: FilterCb, state: FSMContext) -> None:
    await state.clear()
    if await _own_group(query, callback_data.group_id):
        await edit_text(query, *await filter_screen(query.from_user.id, callback_data.group_id))


@router.callback_query(FilterCb.filter(F.action == "reset"))
async def reset_filter(query: CallbackQuery, callback_data: FilterCb) -> None:
    if await _own_group(query, callback_data.group_id):
        await delete_filter(query.from_user.id, callback_data.group_id)
        await query.answer("Теперь в группе работает дефолтный фильтр")
        await edit_text(query, *await filter_screen(query.from_user.id, callback_data.group_id))


@router.callback_query(FilterCb.filter(F.action == "edit"))
async def edit_filter(query: CallbackQuery, callback_data: FilterCb, state: FSMContext) -> None:
    if await _own_group(query, callback_data.group_id):
        await upsert_user(query.from_user.id, query.from_user.username, query.from_user.first_name)
        await state.clear()
        await state.update_data(target="filter", group_id=callback_data.group_id)
        await ask_category(query, state)


'''------------------------------------------------ Filter dialog ------------------------------------------------'''


async def ask_category(query: CallbackQuery, state: FSMContext) -> None:
    categories = await get_active_categories()
    if not categories:
        await edit_text(query, "Категорий пока нет, их добавляет администратор.", UserIKB.back_to_menu())
        return
    await state.set_state(FilterEdit.wait_category)
    await edit_text(query, "<b>🔎 Фильтр · шаг 1 из 3.</b> Выберите категорию.", UserIKB.categories(categories, "flt"))


@router.callback_query(FilterEdit.wait_category, PageCb.filter(F.target == "flt_cat"))
async def categories_page(query: CallbackQuery, callback_data: PageCb) -> None:
    categories = await get_active_categories()
    await edit_text(query, "<b>🔎 Фильтр · шаг 1 из 3.</b> Выберите категорию.", UserIKB.categories(categories, "flt", callback_data.page))


@router.callback_query(FilterEdit.wait_category, CategoryCb.filter(F.flow == "flt"))
async def choose_category(query: CallbackQuery, callback_data: CategoryCb, state: FSMContext) -> None:
    category = await get_category(callback_data.category_id)
    if not category or not category["is_active"]:
        await query.answer("Эта категория сейчас недоступна", show_alert=True)
        return
    await state.update_data(category_id=category["id"], category_name=category["name"], tags={})
    await state.set_state(FilterEdit.wait_tags)
    await show_tags(query, state)


async def show_tags(query: CallbackQuery, state: FSMContext, page: int = 0) -> None:
    data = await state.get_data()
    tags = await get_tags_by_category(data["category_id"])
    chosen: dict[str, str] = data.get("tags", {})
    await edit_text(
        query,
        f"<b>🔎 Фильтр · шаг 2 из 3.</b> {html.escape(data['category_name'])}\n\n"
        "Выберите теги: придут объявления, где есть все выбранные. Без тегов придут все объявления категории.\n\n"
        f"Выбрано: {_hashtags(list(chosen.values()))}",
        UserIKB.tags(tags, {int(tag_id) for tag_id in chosen}, "flt", page),
    )


@router.callback_query(FilterEdit.wait_tags, TagCb.filter((F.flow == "flt") & (F.tag_id == 0)))
async def tags_page(query: CallbackQuery, callback_data: TagCb, state: FSMContext) -> None:
    await show_tags(query, state, callback_data.page)


@router.callback_query(FilterEdit.wait_tags, TagCb.filter(F.flow == "flt"))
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


@router.callback_query(FilterEdit.wait_tags, StepCb.filter(F.step == "flt_tags_done"))
async def tags_done(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FilterEdit.wait_price)
    await edit_text(
        query,
        "<b>🔎 Фильтр · шаг 3 из 3.</b> Цена в рублях.\n\n"
        "Напишите диапазон <code>100000-500000</code>, нижнюю границу <code>от 100000</code> "
        "или верхнюю <code>до 500000</code>.",
        UserIKB.filter_price(),
    )


@router.callback_query(FilterEdit.wait_price, StepCb.filter(F.step == "flt_any_price"))
async def any_price(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await filter_done(query, state, bot, None, None)


@router.message(FilterEdit.wait_price, F.text)
async def price_range(message: Message, state: FSMContext, bot: Bot) -> None:
    parsed = parse_price_range(message.text)
    if parsed is None:
        await message.answer("Не понял цену. Например: <code>100000-500000</code>, <code>от 100000</code>.", reply_markup=UserIKB.filter_price())
        return
    await filter_done(message, state, bot, *parsed)


async def filter_done(event: Message | CallbackQuery, state: FSMContext, bot: Bot, low: int | None, high: int | None) -> None:
    data = await state.get_data()
    await state.clear()
    if "category_id" not in data:  # a double tap
        return
    user_id = event.from_user.id
    tag_ids = [int(tag_id) for tag_id in data.get("tags", {})]

    if data.get("target") == "select":
        flt = {
            "category_id": data["category_id"], "category_name": data["category_name"],
            "tag_ids": tag_ids, "tags": list(data.get("tags", {}).values()), "min_price": low, "max_price": high,
        }
        await run_selection(event, bot, data["groups"], flt)
        return

    group_id = data.get("group_id") or None
    if group_id and not await get_group(group_id):
        await edit_text(event, "Этой группы уже нет в списке.", UserIKB.back_to_menu())
        return
    await save_filter(user_id, group_id, data["category_id"], tag_ids, low, high)
    text, keyboard = await filter_screen(user_id, group_id or 0)
    await edit_text(event, "✅ Фильтр сохранён.\n\n" + text, keyboard)


'''------------------------------------------------ Selection ------------------------------------------------'''


async def _wait_text(user_id: int) -> str | None:
    if is_owner(user_id) or not config.FILTER_COOLDOWN_MINUTES:
        return None
    if until := await cooldown_until(user_id):
        return f"⏳ Следующую подборку можно сделать в {format_dt(datetime.fromisoformat(until), config.TIMEZONE)}."
    return None


async def show_select(query: CallbackQuery, state: FSMContext, page: int = 0) -> None:
    groups = await get_user_groups(query.from_user.id)
    chosen = set((await state.get_data()).get("groups", []))
    await edit_text(
        query,
        "<b>🔎 Подборка · шаг 1 из 2.</b> В какие группы отправить?\n\n"
        f"Выбрано: {len(chosen)} из {len(groups)}. Нажмите на группу, чтобы выбрать её или убрать.",
        UserIKB.select_groups(groups, chosen, page),
    )


@router.callback_query(MenuCb.filter(F.action == "select"))
async def select_start(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    if wait := await _wait_text(query.from_user.id):
        await edit_text(query, wait, UserIKB.back_to_menu())
        return

    groups = await get_user_groups(query.from_user.id)
    if not groups:
        await edit_text(
            query,
            "<b>🔎 Подборка</b>\n\nСначала добавьте группу: туда бот пришлёт подходящие объявления.",
            UserIKB.no_groups(await add_group_url(bot)),
        )
        return

    await state.set_state(Select.choose_groups)
    await state.update_data(groups=[group["group_id"] for group in groups if group["is_enabled"]])
    await show_select(query, state)


@router.callback_query(Select.choose_groups, SelCb.filter(F.action == "page"))
async def select_page(query: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    await show_select(query, state, callback_data.page)


@router.callback_query(Select.choose_groups, SelCb.filter(F.action == "toggle"))
async def select_toggle(query: CallbackQuery, callback_data: SelCb, state: FSMContext) -> None:
    chosen = set((await state.get_data()).get("groups", []))
    chosen ^= {callback_data.group_id}
    await state.update_data(groups=sorted(chosen))
    await show_select(query, state, callback_data.page)


@router.callback_query(Select.choose_groups, SelCb.filter(F.action == "next"))
async def select_next(query: CallbackQuery, state: FSMContext) -> None:
    if not (await state.get_data()).get("groups"):
        await query.answer("Выберите хотя бы одну группу", show_alert=True)
        return
    await state.set_state(Select.choose_mode)
    await edit_text(
        query,
        "<b>🔎 Подборка · шаг 2 из 2.</b> Какие объявления отправить?\n\n"
        "<b>По фильтрам групп:</b> каждой группе по её фильтру (свой или дефолтный).\n"
        "<b>Задать фильтр сейчас:</b> один фильтр для всех выбранных групп, он не сохраняется.",
        UserIKB.select_mode(),
    )


@router.callback_query(Select.choose_mode, SelCb.filter(F.action == "new"))
async def select_new_filter(query: CallbackQuery, state: FSMContext) -> None:
    groups = (await state.get_data()).get("groups", [])
    await state.clear()
    await state.update_data(target="select", groups=groups)
    await ask_category(query, state)


@router.callback_query(Select.choose_mode, SelCb.filter(F.action == "by_filters"))
async def select_by_filters(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    groups = (await state.get_data()).get("groups", [])
    await state.clear()
    if groups:
        await run_selection(query, bot, groups, None)


async def run_selection(event: Message | CallbackQuery, bot: Bot, group_ids: list[int], flt: dict | None) -> None:
    """:param flt: one filter for all groups, or None to use each group's own (or common) filter."""
    user_id = event.from_user.id
    # Taken before any await: a second tap handled at the same time stops here
    if user_id in _running:
        return
    _running.add(user_id)
    started = False
    try:
        started = await _run_selection(event, bot, group_ids, flt)
    finally:
        if not started:  # otherwise the delivery task frees the slot when it ends
            _running.discard(user_id)


async def _run_selection(event: Message | CallbackQuery, bot: Bot, group_ids: list[int], flt: dict | None) -> bool:
    """:return: True if a delivery was started."""
    user_id = event.from_user.id
    if wait := await _wait_text(user_id):
        await edit_text(event, wait, UserIKB.back_to_menu())
        return False

    plan, skipped = [], []
    for group_id in group_ids:
        group = await get_group(group_id)
        if not group or group["owner_telegram_id"] != user_id:
            continue
        group_filter = flt or await get_effective_filter(user_id, group_id)
        if not group_filter:
            skipped.append(f"«{_title(group)}»: не задан фильтр")
            continue
        ad_ids = await find_ads_for_group(
            group_id, group_filter["category_id"], group_filter["tag_ids"],
            group_filter["min_price"], group_filter["max_price"], config.FILTER_LIMIT,
        )
        if ad_ids:
            plan.append((group, ad_ids))
        else:
            skipped.append(f"«{_title(group)}»: новых объявлений нет")

    if not plan:
        await edit_text(
            event,
            "🤷 <b>Отправлять нечего.</b>\n\n" + "\n".join(skipped)
            + "\n\nПопробуйте расширить фильтр. Подборка не засчитана.",
            markup([button("📦 Мои группы и фильтры", MenuCb(action="groups"))], [button("🏠 В меню", MenuCb(action="main"))]),
        )
        return False

    if config.FILTER_COOLDOWN_MINUTES and not is_owner(user_id):
        until = datetime.now(timezone.utc) + timedelta(minutes=config.FILTER_COOLDOWN_MINUTES)
        await start_cooldown(user_id, until.isoformat(), config.FILTER_COOLDOWN_MINUTES * 60)

    total = sum(len(ad_ids) for _, ad_ids in plan)
    minutes = max(1, math.ceil(total * GROUP_SEND_DELAY / 60))
    lines = [f"📤 <b>Отправляю {total} объявл.</b>, это займёт до {minutes} мин.\n"]
    lines += [f"«{_title(group)}»: {len(ad_ids)}" for group, ad_ids in plan]
    lines += skipped
    if flt:
        lines.append("\n" + describe(flt))
    lines.append("\nКогда всё уйдёт, бот пришлёт отчёт.")
    await edit_text(event, "\n".join(lines), UserIKB.back_to_menu())

    task = asyncio.create_task(deliver(bot, user_id, plan))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    task.add_done_callback(lambda _: _running.discard(user_id))
    return True


async def deliver(bot: Bot, user_id: int, plan: list[tuple[dict, list[int]]]) -> None:
    report, sent_total = [], 0
    for group, ad_ids in plan:
        try:
            sent, error = await send_ads_to_group(bot, group["group_id"], ad_ids, get_ad, mark_sent)
        except Exception:
            log.exception(f"[deliver] Selection to group {group['group_id']} failed")
            sent, error = 0, "внутренняя ошибка"
        sent_total += sent
        if error is None:
            report.append(f"🟢 «{_title(group)}»: {sent} объявл.")
        else:
            report.append(f"🔴 «{_title(group)}»: {sent} из {len(ad_ids)}, бот не может писать в группу")

    text = "📬 <b>Подборка доставлена</b>\n\n" + "\n".join(report)
    if any(line.startswith("🔴") for line in report):
        text += "\n\nПроверьте права бота в этих группах: «📦 Мои группы» → «🔄 Обновить»."
    if sent_total == 0:
        await reset_cooldown(user_id)
        text += "\n\nНичего не отправлено, поэтому подборка не засчитана."
    await send_to_user(bot, text, user_id)
