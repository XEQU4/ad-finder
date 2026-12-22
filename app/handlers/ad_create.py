"""
Creating a post: category -> photos/videos with the text (or just text) -> price -> contact -> tags ->
publication time -> display period -> preview -> payment (if posts are paid).
"""
import contextlib
import html
import logging
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.categories import get_active_categories, get_category
from app.db.tags import get_tags, get_tags_by_category
from app.db.users import upsert_user
from app.keyboards.callbacks import CategoryCb, DaysCb, MenuCb, PageCb, StepCb, TagCb, TimeCb
from app.keyboards.user_ikb import UserIKB
from app.redis.functions import clear_media, first_time, keep_caption, push_media, remember_screen, take_caption, take_media
from app.db.ads import TooManyWaitingPosts
from app.services.payments import post_cost, send_post_invoice, waiting_limit_reached, waiting_limit_text
from app.services.roles import max_waiting_posts
from app.services.posts import MAX_DESCRIPTION_TEXT_ONLY, MAX_DESCRIPTION_WITH_MEDIA, send_ad_messages
from app.services.publishing import PUBLISH_NOW_WINDOW, create_from_draft, is_later, launch
from app.utils import time_pick
from app.utils.fsm import AdAdd
from app.utils.parsing import format_dt, parse_days, parse_price, parse_publish_time, parse_tags_input
from app.utils.screen import clear_screen
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

MIN_DESCRIPTION = 10
MAX_CONTACT = 64
STEPS = 7


def _step(number: int, text: str) -> str:
    return f"<b>Шаг {number} из {STEPS}.</b> {text}"


def _tag_names(data: dict) -> list[str]:
    return list(data.get("tags", {}).values()) + data.get("new_tags", [])


def _hashtags(names: list[str]) -> str:
    return " ".join(f"#{name}" for name in names) or "пока нет"


def _check_description(text: str, has_media: bool) -> str | None:
    """:return: what is wrong with the text, or None."""
    limit = MAX_DESCRIPTION_WITH_MEDIA if has_media else MAX_DESCRIPTION_TEXT_ONLY
    if len(text) < MIN_DESCRIPTION:
        return f"Текст слишком короткий: нужно хотя бы {MIN_DESCRIPTION} символов."
    if len(text) > limit:
        return f"Текст слишком длинный: {len(text)} из {limit} символов. Сократите его."
    return None


'''------------------------------------------------ Start ------------------------------------------------'''


@router.callback_query(MenuCb.filter(F.action == "create"))
async def create_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await clear_media(query.from_user.id)

    if config.CHANNEL is None:
        await edit_text(query, "Канал для постов пока не подключён. Загляните позже.", UserIKB.back_to_menu())
        return

    categories = await get_active_categories()
    if not categories:
        await edit_text(query, "Категорий пока нет: их добавляет администратор. Загляните позже.", UserIKB.back_to_menu())
        return

    await state.set_state(AdAdd.wait_category)
    await edit_text(query, "<b>📌 Новый пост</b>\n\n" + _step(1, "Выберите категорию."), UserIKB.categories(categories, "ad"))


@router.callback_query(AdAdd.wait_category, PageCb.filter(F.target == "ad_cat"))
async def categories_page(query: CallbackQuery, callback_data: PageCb) -> None:
    categories = await get_active_categories()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=UserIKB.categories(categories, "ad", callback_data.page))
    await query.answer()


@router.callback_query(AdAdd.wait_category, CategoryCb.filter(F.flow == "ad"))
async def choose_category(query: CallbackQuery, callback_data: CategoryCb, state: FSMContext) -> None:
    category = await get_category(callback_data.category_id)
    if not category or not category["is_active"]:
        await query.answer("Эта категория сейчас недоступна", show_alert=True)
        return

    await state.update_data(category_id=category["id"], category_name=category["name"], tags={}, new_tags=[])
    await state.set_state(AdAdd.wait_content)
    await edit_text(
        query,
        f"<b>📌 Новый пост · {html.escape(category['name'])}</b>\n\n"
        + _step(2, "Отправьте объявление одним сообщением: фото или видео с описанием в подписи "
                   f"(можно альбомом, до {config.MAX_MEDIA} шт.).\n\n"
                   "Без фото просто напишите текст: что продаёте, состояние, город."),
        UserIKB.content_step(has_media=False),
    )


'''------------------------------------------------ Content ------------------------------------------------'''


@router.message(AdAdd.wait_content, F.photo | F.video)
async def add_media(message: Message) -> None:
    user_id = message.from_user.id
    media_type, file_id = ("photo", message.photo[-1].file_id) if message.photo else ("video", message.video.file_id)

    if message.caption:
        await keep_caption(user_id, message.caption.strip())

    if not await push_media(user_id, media_type, file_id, config.MAX_MEDIA):
        if await first_time(f"media_full:{user_id}", 10):
            await message.answer(
                f"⚠️ В посте может быть не больше {config.MAX_MEDIA} фото и видео, лишние не добавлены.",
                reply_markup=UserIKB.content_step(has_media=True),
            )
        return

    # One answer per album, not per photo
    if message.media_group_id and not await first_time(f"media_album:{message.media_group_id}", 60):
        return

    await message.answer(
        "📎 Добавлено. Можно отправить ещё фото или нажать «Продолжить».\n\n"
        "Если описания не было в подписи, бот попросит его на следующем шаге.",
        reply_markup=UserIKB.content_step(has_media=True),
    )


@router.message(AdAdd.wait_content, F.text)
async def add_text(message: Message, state: FSMContext) -> None:
    """Text alone is the post's text. Photos sent before it stay in the post."""
    media = await take_media(message.from_user.id)
    await take_caption(message.from_user.id)
    await state.update_data(media=media)
    await set_description(message, state, message.text.strip())


@router.message(AdAdd.wait_content)
async def wrong_content(message: Message) -> None:
    await message.answer("Пришлите фото, видео или текст объявления.", reply_markup=UserIKB.content_step(has_media=False))


@router.callback_query(AdAdd.wait_content, StepCb.filter(F.step == "content_done"))
async def content_done(query: CallbackQuery, state: FSMContext) -> None:
    media = await take_media(query.from_user.id)
    caption = await take_caption(query.from_user.id)
    if not media:
        await query.answer("Сначала отправьте фото, видео или текст", show_alert=True)
        return

    await state.update_data(media=media)
    if caption:
        await query.answer()
        await set_description(query.message, state, caption)
        return

    await state.set_state(AdAdd.wait_description)
    await edit_text(
        query,
        f"📎 Фото и видео: <b>{len(media)}</b>.\n\nТеперь напишите текст объявления: что продаёте, состояние, город.",
        UserIKB.cancel(),
    )


@router.message(AdAdd.wait_description, F.text)
async def add_description(message: Message, state: FSMContext) -> None:
    await set_description(message, state, message.text.strip())


@router.message(AdAdd.wait_description)
async def wrong_description(message: Message) -> None:
    await message.answer("Напишите текст объявления обычным сообщением.")


async def set_description(message: Message, state: FSMContext, text: str) -> None:
    data = await state.get_data()
    if error := _check_description(text, bool(data.get("media"))):
        await state.set_state(AdAdd.wait_description)
        await message.answer(f"{error}\n\nНапишите текст ещё раз.", reply_markup=UserIKB.cancel())
        return

    await state.update_data(description=text)
    await state.set_state(AdAdd.wait_price)
    await message.answer(
        _step(3, "Укажите цену в рублях, например <code>150000</code> или <code>1 500 000</code>."),
        reply_markup=UserIKB.cancel(),
    )


'''------------------------------------------------ Price, contact ------------------------------------------------'''


@router.message(AdAdd.wait_price, F.text)
async def add_price(message: Message, state: FSMContext) -> None:
    price = parse_price(message.text)
    if price is None:
        await message.answer("Не понял цену. Напишите число, например <code>150000</code>.", reply_markup=UserIKB.cancel())
        return

    await state.update_data(price=price)
    await state.set_state(AdAdd.wait_contact)
    await message.answer(
        _step(4, "Как с вами связаться? Напишите номер телефона или @username.\n\n"
                 "Контакт будет виден всем в канале. Можно пропустить, тогда покупатели напишут вам в Telegram сами."),
        reply_markup=UserIKB.skip("contact_skip"),
    )


@router.message(AdAdd.wait_price)
async def wrong_price(message: Message) -> None:
    await message.answer("Напишите цену числом, например <code>150000</code>.", reply_markup=UserIKB.cancel())


@router.message(AdAdd.wait_contact, F.text)
async def add_contact(message: Message, state: FSMContext) -> None:
    contact = " ".join(message.text.split())
    if not 3 <= len(contact) <= MAX_CONTACT:
        await message.answer(f"Контакт должен быть от 3 до {MAX_CONTACT} символов.", reply_markup=UserIKB.skip("contact_skip"))
        return

    await state.update_data(contact=contact)
    await state.set_state(AdAdd.wait_tags)
    await show_tags(message, state)


@router.callback_query(AdAdd.wait_contact, StepCb.filter(F.step == "contact_skip"))
async def skip_contact(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(contact=None)
    await state.set_state(AdAdd.wait_tags)
    await show_tags(query, state)


@router.message(AdAdd.wait_contact)
async def wrong_contact(message: Message) -> None:
    await message.answer("Напишите контакт текстом или нажмите «Пропустить».", reply_markup=UserIKB.skip("contact_skip"))


'''------------------------------------------------ Tags ------------------------------------------------'''


async def show_tags(event: Message | CallbackQuery, state: FSMContext, page: int = 0) -> None:
    data = await state.get_data()
    tags = await get_tags_by_category(data["category_id"])
    selected = {int(tag_id) for tag_id in data.get("tags", {})}
    names = _tag_names(data)

    text = _step(
        5,
        f"Выберите теги, по ним пост найдут в подборках. Нужен хотя бы 1, можно до {config.MAX_TAGS}.\n\n"
        f"Выбрано ({len(names)}/{config.MAX_TAGS}): {_hashtags(names)}",
    )
    if not tags:
        text += "\n\nВ этой категории тегов ещё нет, добавьте свои кнопкой «➕ Новые теги»."

    allow_new = len(data.get("new_tags", [])) < config.MAX_NEW_TAGS and len(names) < config.MAX_TAGS
    await edit_text(event, text, UserIKB.tags(tags, selected, "ad", page, allow_new))


@router.callback_query(AdAdd.wait_tags, TagCb.filter((F.flow == "ad") & (F.tag_id == 0)))
async def tags_page(query: CallbackQuery, callback_data: TagCb, state: FSMContext) -> None:
    await show_tags(query, state, callback_data.page)


@router.callback_query(AdAdd.wait_tags, TagCb.filter(F.flow == "ad"))
async def toggle_tag(query: CallbackQuery, callback_data: TagCb, state: FSMContext) -> None:
    data = await state.get_data()
    chosen: dict[str, str] = data.get("tags", {})
    key = str(callback_data.tag_id)

    if key in chosen:
        del chosen[key]
    else:
        if len(_tag_names(data)) >= config.MAX_TAGS:
            await query.answer(f"Можно выбрать не больше {config.MAX_TAGS} тегов", show_alert=True)
            return
        tags = await get_tags([callback_data.tag_id])
        if not tags or tags[0]["category_id"] != data["category_id"]:
            await query.answer("Этот тег недоступен", show_alert=True)
            return
        chosen[key] = tags[0]["name"]

    await state.update_data(tags=chosen)
    await show_tags(query, state, callback_data.page)


@router.callback_query(AdAdd.wait_tags, StepCb.filter(F.step == "tags_new"))
async def new_tags_start(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    left = min(config.MAX_NEW_TAGS - len(data.get("new_tags", [])), config.MAX_TAGS - len(_tag_names(data)))
    if left <= 0:
        await query.answer("Больше тегов добавить нельзя", show_alert=True)
        return

    await state.set_state(AdAdd.wait_new_tags)
    await edit_text(
        query,
        f"Напишите новые теги через пробел, можно ещё {left}.\n"
        "Например: <code>красное седан автомат</code>\n\n"
        "Тег из двух слов пишите через «_»: <code>левый_руль</code>.",
        UserIKB.new_tags_back(),
    )


@router.callback_query(AdAdd.wait_new_tags, StepCb.filter(F.step == "tags_back"))
async def new_tags_back(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdAdd.wait_tags)
    await show_tags(query, state)


@router.message(AdAdd.wait_new_tags, F.text)
async def add_new_tags(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    chosen: dict[str, str] = data.get("tags", {})
    new_tags: list[str] = data.get("new_tags", [])
    existing = {tag["name"]: tag["id"] for tag in await get_tags_by_category(data["category_id"])}

    tags, rejected = parse_tags_input(message.text)
    skipped = []

    for tag in tags:
        if tag in chosen.values() or tag in new_tags:
            continue
        if len(chosen) + len(new_tags) >= config.MAX_TAGS:
            skipped.append(tag)
        elif tag in existing:
            # The tag already exists in the category: just select it, it is not a new one
            chosen[str(existing[tag])] = tag
        elif len(new_tags) >= config.MAX_NEW_TAGS:
            skipped.append(tag)
        else:
            new_tags.append(tag)

    await state.update_data(tags=chosen, new_tags=new_tags)
    await state.set_state(AdAdd.wait_tags)

    notes = []
    if rejected:
        notes.append("Не подошли (нужно от 2 до 30 букв или цифр): " + ", ".join(html.escape(r) for r in rejected))
    if skipped:
        notes.append("Не добавлены, достигнут лимит: " + ", ".join(skipped))
    if notes:
        await message.answer("⚠️ " + "\n".join(notes))

    await show_tags(message, state)


@router.message(AdAdd.wait_new_tags)
async def wrong_new_tags(message: Message) -> None:
    await message.answer("Напишите теги текстом через пробел.")


@router.callback_query(AdAdd.wait_tags, StepCb.filter(F.step == "ad_tags_done"))
async def tags_done(query: CallbackQuery, state: FSMContext) -> None:
    if not _tag_names(await state.get_data()):
        await query.answer("Выберите хотя бы один тег", show_alert=True)
        return

    await state.set_state(AdAdd.wait_publish_date)
    await edit_text(query, _step(6, "Когда опубликовать пост?"), UserIKB.publish_time())


'''-------------------------------------------- Publication time --------------------------------------------'''


@router.callback_query(AdAdd.wait_publish_date, StepCb.filter(F.step == "publish_now"))
async def publish_now(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(publish_at=time_pick.now().isoformat())
    await ask_duration(query, state)


@router.callback_query(AdAdd.wait_publish_date, StepCb.filter(F.step == "publish_pick"))
async def publish_pick(query: CallbackQuery, state: FSMContext) -> None:
    if await waiting_limit_reached(query.from_user.id):
        await query.answer(
            waiting_limit_text(await max_waiting_posts(query.from_user.id)) + " Сейчас можно опубликовать только сразу.",
            show_alert=True,
        )
        return
    moment = time_pick.initial()
    await state.update_data(pick_at=moment.isoformat())
    await state.set_state(AdAdd.wait_time_pick)
    await edit_text(query, time_pick.picker_text(_step(6, "Время публикации:"), moment), UserIKB.time_picker())


@router.callback_query(AdAdd.wait_time_pick, TimeCb.filter())
async def move_time(query: CallbackQuery, callback_data: TimeCb, state: FSMContext) -> None:
    moment = time_pick.shift((await state.get_data()).get("pick_at"), callback_data.minutes)
    await state.update_data(pick_at=moment.isoformat())
    await edit_text(query, time_pick.picker_text(_step(6, "Время публикации:"), moment), UserIKB.time_picker())


@router.message(AdAdd.wait_time_pick, F.text)
async def typed_time(message: Message, state: FSMContext) -> None:
    moment = parse_publish_time(message.text, time_pick.now(), config.TIMEZONE)
    if moment is None:
        await message.answer("Не понял время. Напишите, например, <code>25.12 18:30</code> или <code>18:30</code>.")
        return
    moment = time_pick.clamp(moment)
    await state.update_data(pick_at=moment.isoformat())
    await message.answer(time_pick.picker_text(_step(6, "Время публикации:"), moment), reply_markup=UserIKB.time_picker())


@router.callback_query(AdAdd.wait_time_pick, StepCb.filter(F.step == "time_done"))
async def time_done(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    moment = time_pick.clamp(datetime.fromisoformat(data.get("pick_at") or time_pick.initial().isoformat()))
    await state.update_data(publish_at=moment.isoformat())
    await ask_duration(query, state)


async def ask_duration(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdAdd.wait_duration)
    price = await post_cost(query.from_user.id, 1)
    await edit_text(
        query,
        _step(7, f"Сколько дней показывать пост в подборках? Выберите или напишите число от 1 до {config.MAX_ACTIVE_DAYS}.")
        + (f"\n\nСтоимость: {price} ⭐ за день." if price else ""),
        UserIKB.duration(config.MAX_ACTIVE_DAYS),
    )


'''--------------------------------------------- Display period ---------------------------------------------'''


@router.callback_query(AdAdd.wait_duration, DaysCb.filter())
async def duration_button(query: CallbackQuery, callback_data: DaysCb, state: FSMContext, bot: Bot) -> None:
    if not 1 <= callback_data.days <= config.MAX_ACTIVE_DAYS:
        await query.answer("Этот срок недоступен", show_alert=True)
        return
    with contextlib.suppress(TelegramBadRequest):  # the press may be too old to answer
        await query.answer()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()
    await show_preview(query.from_user.id, state, bot, callback_data.days)


@router.message(AdAdd.wait_duration)
async def duration_text(message: Message, state: FSMContext, bot: Bot) -> None:
    days = parse_days(message.text or "", config.MAX_ACTIVE_DAYS)
    if days is None:
        await message.answer(
            f"Напишите число дней от 1 до {config.MAX_ACTIVE_DAYS}, например <code>10</code>.",
            reply_markup=UserIKB.duration(config.MAX_ACTIVE_DAYS),
        )
        return
    await show_preview(message.from_user.id, state, bot, days)


async def show_preview(chat_id: int, state: FSMContext, bot: Bot, active_days: int) -> None:
    await state.update_data(active_days=active_days)
    await state.set_state(AdAdd.confirm)
    data = await state.get_data()

    preview = {
        "description": data["description"],
        "price": data["price"],
        "category_name": data["category_name"],
        "contact": data.get("contact"),
        "tags": _tag_names(data),
        "media": [tuple(item) for item in data.get("media", [])],
    }
    await clear_screen(bot, chat_id)  # an earlier preview, if the period was typed again
    try:
        sent = await send_ad_messages(bot, chat_id, preview)
        await remember_screen(chat_id, [message.message_id for message in sent])
    except TelegramBadRequest as e:
        log.warning(f"[show_preview] Preview failed for {chat_id}: {e}")
        await bot.send_message(chat_id, "Не получилось показать предпросмотр. Проверьте фото и видео.")

    publish_at = datetime.fromisoformat(data["publish_at"])
    when = "сразу" if publish_at - time_pick.now() < PUBLISH_NOW_WINDOW else format_dt(publish_at, config.TIMEZONE)
    stars = await post_cost(chat_id, active_days)
    question = await bot.send_message(
        chat_id,
        "👆 <b>Так пост будет выглядеть в канале.</b>\n\n"
        f"🕓 Публикация: <b>{when}</b>\n"
        f"📆 В подборках: <b>{active_days} дн.</b>\n"
        + (f"⭐ Стоимость: <b>{stars}</b>\n" if stars else "")
        + "\nВсё верно?",
        reply_markup=UserIKB.confirm_ad(stars),
    )
    await remember_screen(chat_id, [question.message_id])


'''------------------------------------------------ Confirm ------------------------------------------------'''


@router.callback_query(AdAdd.confirm, StepCb.filter(F.step == "confirm"))
async def confirm_ad(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    user = query.from_user
    await state.clear()
    with contextlib.suppress(TelegramBadRequest):  # the press may be too old to answer
        await query.answer()
    if "active_days" not in data:  # a double tap, or a draft started before the bot was updated
        return

    # The preview and the question go away: the post itself is in the channel, or in "🕓 Ожидают"
    await clear_screen(bot, user.id)

    await upsert_user(user.id, user.username, user.first_name)

    if is_later(data) and await waiting_limit_reached(user.id):
        await query.message.answer(waiting_limit_text(await max_waiting_posts(user.id)), reply_markup=UserIKB.back_to_menu())
        return

    if stars := await post_cost(user.id, data["active_days"]):
        # The post is created after the payment, see services/payments.py
        await send_post_invoice(bot, user.id, data, stars)
        return

    try:
        ad_id = await create_from_draft(user.id, data)
    except TooManyWaitingPosts:  # two posts confirmed at once
        await query.message.answer(waiting_limit_text(await max_waiting_posts(user.id)), reply_markup=UserIKB.back_to_menu())
        return
    await launch(bot, user.id, ad_id, datetime.fromisoformat(data["publish_at"]))
