"""
Creating a post: category -> photos/videos -> text -> price -> tags -> publication time -> preview.
"""
import contextlib
import html
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from asyncpg import UniqueViolationError

from app.config import config
from app.db.ads import create_scheduled_ad, get_scheduled_ad
from app.db.categories import get_active_categories, get_category
from app.db.tags import get_tags, get_tags_by_category
from app.db.users import upsert_user
from app.keyboards.callbacks import CategoryCb, MenuCb, PageCb, StepCb, TagCb
from app.keyboards.user_ikb import UserIKB
from app.redis.functions import clear_media, first_time, push_media, take_media
from app.scheduler.ad_publish import publish_ad, schedule_publish
from app.services.payments import pay_for_ad
from app.services.posts import MAX_DESCRIPTION_TEXT_ONLY, MAX_DESCRIPTION_WITH_MEDIA, send_ad
from app.utils.fsm import AdAdd
from app.utils.parsing import format_dt, parse_price, parse_publish_time, parse_tags_input
from app.utils.text import edit_text

log = logging.getLogger(__name__)

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

MIN_DESCRIPTION = 10
# A post scheduled closer than this is published right away
PUBLISH_NOW_WINDOW = timedelta(seconds=30)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _description_limit(data: dict) -> int:
    return MAX_DESCRIPTION_WITH_MEDIA if data.get("media") else MAX_DESCRIPTION_TEXT_ONLY


def _tag_names(data: dict) -> list[str]:
    return list(data.get("tags", {}).values()) + data.get("new_tags", [])


def _hashtags(names: list[str]) -> str:
    return " ".join(f"#{name}" for name in names) or "—"


'''------------------------------------------------ Start ------------------------------------------------'''


@router.callback_query(MenuCb.filter(F.action == "create"))
async def create_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await clear_media(query.from_user.id)

    pending = await get_scheduled_ad(query.from_user.id)
    if pending:
        await edit_text(
            query,
            "<b>🕓 У вас уже есть пост, который ждёт публикации</b> "
            f"({format_dt(pending['publish_at'], config.TIMEZONE)}).\n\n"
            "Новый пост можно создать после его публикации — бот пришлёт уведомление. "
            "Или удалите ожидающий пост.",
            UserIKB.pending_ad(pending["id"]),
            "create_start",
        )
        return

    categories = await get_active_categories()
    if not categories:
        await edit_text(
            query,
            "Пока нет ни одной категории — их добавляет владелец бота. Загляните позже.",
            UserIKB.back_to_menu(),
            "create_start",
        )
        return

    await state.set_state(AdAdd.wait_category)
    await edit_text(
        query,
        "<b>📌 Новый пост</b>\n\nШаг 1 из 6. Выберите категорию:",
        UserIKB.categories(categories, "ad"),
        "create_start",
    )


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
    await state.set_state(AdAdd.wait_medias)
    await edit_text(
        query,
        f"<b>📌 Новый пост · {html.escape(category['name'])}</b>\n\n"
        f"Шаг 2 из 6. Отправьте фото или видео для поста — до {config.MAX_MEDIA} шт., можно альбомом.\n"
        "Когда закончите, нажмите «Далее». Пост без медиа — просто нажмите «Далее».",
        UserIKB.media_step(),
        "choose_category",
    )


'''------------------------------------------------ Media ------------------------------------------------'''


@router.message(AdAdd.wait_medias, F.photo | F.video)
async def add_media(message: Message) -> None:
    user_id = message.from_user.id
    media_type, file_id = ("photo", message.photo[-1].file_id) if message.photo else ("video", message.video.file_id)

    added = await push_media(user_id, media_type, file_id, config.MAX_MEDIA)

    if not added:
        if await first_time(f"media_full:{user_id}", 10):
            await message.answer(
                f"⚠️ В посте может быть не больше {config.MAX_MEDIA} фото и видео — лишние не добавлены.",
                reply_markup=UserIKB.media_step(),
            )
        return

    # One answer per album, not per photo
    if message.media_group_id and not await first_time(f"media_album:{message.media_group_id}", 60):
        return

    await message.answer(
        "📎 Добавлено. Можно отправить ещё или нажать «Далее».",
        reply_markup=UserIKB.media_step(),
    )


@router.message(AdAdd.wait_medias)
async def wrong_media(message: Message) -> None:
    await message.answer(
        "Пришлите фото или видео — или нажмите «Далее», чтобы сделать пост без них.",
        reply_markup=UserIKB.media_step(),
    )


@router.callback_query(AdAdd.wait_medias, StepCb.filter(F.step == "media_done"))
async def media_done(query: CallbackQuery, state: FSMContext) -> None:
    media = await take_media(query.from_user.id)
    await state.update_data(media=media)
    await state.set_state(AdAdd.wait_description)

    limit = _description_limit({"media": media})
    await edit_text(
        query,
        f"Медиа в посте: <b>{len(media)}</b>.\n\n"
        f"Шаг 3 из 6. Напишите текст объявления (до {limit} символов): что предлагаете, "
        "состояние, город, как с вами связаться.",
        UserIKB.cancel(),
        "media_done",
    )


'''---------------------------------------------- Text, price ----------------------------------------------'''


@router.message(AdAdd.wait_description, F.text)
async def add_description(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    text = message.text.strip()
    limit = _description_limit(data)

    if len(text) < MIN_DESCRIPTION:
        await message.answer(f"Текст слишком короткий — напишите хотя бы {MIN_DESCRIPTION} символов.")
        return
    if len(text) > limit:
        await message.answer(f"Текст слишком длинный: {len(text)} из {limit} символов. Сократите его, пожалуйста.")
        return

    await state.update_data(description=text)
    await state.set_state(AdAdd.wait_price)
    await message.answer(
        "Шаг 4 из 6. Укажите цену в рублях, например <code>150000</code> или <code>1 500 000</code>.",
        reply_markup=UserIKB.cancel(),
    )


@router.message(AdAdd.wait_description)
async def wrong_description(message: Message) -> None:
    await message.answer("Нужен текст объявления — просто напишите его сообщением.")


@router.message(AdAdd.wait_price, F.text)
async def add_price(message: Message, state: FSMContext) -> None:
    price = parse_price(message.text)
    if price is None:
        await message.answer("Не понял цену. Напишите число, например <code>150000</code>.")
        return

    await state.update_data(price=price)
    await state.set_state(AdAdd.wait_tags)
    await show_tags(message, state)


@router.message(AdAdd.wait_price)
async def wrong_price(message: Message) -> None:
    await message.answer("Напишите цену числом, например <code>150000</code>.")


'''------------------------------------------------ Tags ------------------------------------------------'''


async def show_tags(event: Message | CallbackQuery, state: FSMContext, page: int = 0) -> None:
    data = await state.get_data()
    tags = await get_tags_by_category(data["category_id"])
    selected = {int(tag_id) for tag_id in data.get("tags", {})}
    new_tags = data.get("new_tags", [])
    names = _tag_names(data)

    text = (
        f"Шаг 5 из 6. Выберите теги — по ним пост найдут в подборках. "
        f"Минимум 1, максимум {config.MAX_TAGS}, новых можно добавить до {config.MAX_NEW_TAGS}.\n\n"
        f"Выбрано ({len(names)}/{config.MAX_TAGS}): {_hashtags(names)}"
    )
    if not tags:
        text += "\n\nВ этой категории пока нет тегов — добавьте свои кнопкой «➕ Новые теги»."

    allow_new = len(new_tags) < config.MAX_NEW_TAGS and len(names) < config.MAX_TAGS
    await edit_text(event, text, UserIKB.tags(tags, selected, "ad", page, allow_new), "show_tags")


@router.callback_query(AdAdd.wait_tags, PageCb.filter(F.target == "ad_tags"))
async def tags_page(query: CallbackQuery, callback_data: PageCb, state: FSMContext) -> None:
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
        f"Напишите новые теги через запятую — можно ещё {left}.\n"
        "Например: <code>красное, легковое, седан</code>\n\n"
        "Тег — одно-два слова; пробелы заменятся на «_».",
        UserIKB.new_tags_back(),
        "new_tags_start",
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
        notes.append("Не подошли (2–30 букв или цифр): " + ", ".join(html.escape(r) for r in rejected))
    if skipped:
        notes.append("Не добавлены из-за лимита: " + ", ".join(skipped))
    if notes:
        await message.answer("⚠️ " + "\n".join(notes))

    await show_tags(message, state)


@router.message(AdAdd.wait_new_tags)
async def wrong_new_tags(message: Message) -> None:
    await message.answer("Напишите теги текстом через запятую.")


@router.callback_query(AdAdd.wait_tags, StepCb.filter(F.step == "ad_tags_done"))
async def tags_done(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not _tag_names(data):
        await query.answer("Выберите хотя бы один тег", show_alert=True)
        return

    await state.set_state(AdAdd.wait_publish_date)
    await edit_text(
        query,
        "Шаг 6 из 6. Когда опубликовать пост?\n\n"
        "Выберите вариант или напишите дату и время "
        f"({format_dt(_now(), config.TIMEZONE).split()[-1]}), например <code>25.12 18:30</code> "
        f"или просто <code>18:30</code>. Не позже чем через {config.MAX_PUBLISH_DELAY_DAYS} дн.",
        UserIKB.publish_time(),
        "tags_done",
    )


'''-------------------------------------------- Publication time --------------------------------------------'''


async def set_publish_time(event: Message | CallbackQuery, state: FSMContext, bot: Bot, publish_at: datetime) -> None:
    now = _now()
    if publish_at < now - timedelta(minutes=1):
        await edit_text(event, "Это время уже прошло — выберите другое.", UserIKB.publish_time())
        return
    if publish_at > now + timedelta(days=config.MAX_PUBLISH_DELAY_DAYS):
        await edit_text(
            event,
            f"Слишком далеко: публикацию можно запланировать не позже чем через "
            f"{config.MAX_PUBLISH_DELAY_DAYS} дн.",
            UserIKB.publish_time(),
        )
        return

    publish_at = max(publish_at, now)
    await state.update_data(publish_at=publish_at.isoformat())
    await state.set_state(AdAdd.confirm)

    data = await state.get_data()
    chat_id = event.chat.id if isinstance(event, Message) else event.message.chat.id
    if isinstance(event, CallbackQuery):
        await event.answer()

    preview = {
        "description": data["description"],
        "price": data["price"],
        "category_name": data["category_name"],
        "tags": _tag_names(data),
        "media": [tuple(item) for item in data.get("media", [])],
    }
    try:
        await send_ad(bot, chat_id, preview)
    except TelegramBadRequest as e:
        log.warning(f"[set_publish_time] Preview failed for {chat_id}: {e}")
        await bot.send_message(chat_id, "Не получилось показать предпросмотр — проверьте фото и видео.")

    when = "сразу" if publish_at - now < PUBLISH_NOW_WINDOW else format_dt(publish_at, config.TIMEZONE)
    await bot.send_message(
        chat_id,
        f"👆 Так будет выглядеть пост.\n\n"
        f"🕓 Публикация: <b>{when}</b>\n"
        f"📆 В подборках: {config.AD_ACTIVE_DAYS} дн. после публикации\n\n"
        "Всё верно?",
        reply_markup=UserIKB.confirm_ad(),
    )


@router.callback_query(AdAdd.wait_publish_date, StepCb.filter(F.step.in_({"publish_now", "publish_1h", "publish_tomorrow"})))
async def publish_time_button(query: CallbackQuery, callback_data: StepCb, state: FSMContext, bot: Bot) -> None:
    now = _now()
    if callback_data.step == "publish_now":
        publish_at = now
    elif callback_data.step == "publish_1h":
        publish_at = now + timedelta(hours=1)
    else:
        tomorrow = now.astimezone(config.TIMEZONE) + timedelta(days=1)
        publish_at = tomorrow.replace(hour=10, minute=0, second=0, microsecond=0)

    await set_publish_time(query, state, bot, publish_at)


@router.message(AdAdd.wait_publish_date, F.text)
async def publish_time_text(message: Message, state: FSMContext, bot: Bot) -> None:
    publish_at = parse_publish_time(message.text, _now(), config.TIMEZONE)
    if publish_at is None:
        await message.answer(
            "Не понял дату. Напишите, например, <code>25.12 18:30</code> или <code>18:30</code>.",
            reply_markup=UserIKB.publish_time(),
        )
        return

    await set_publish_time(message, state, bot, publish_at)


'''------------------------------------------------ Confirm ------------------------------------------------'''


@router.callback_query(AdAdd.confirm, StepCb.filter(F.step == "confirm"))
async def confirm_ad(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    user = query.from_user
    await state.clear()

    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=None)

    await upsert_user(user.id, user.username, user.first_name)

    if not await pay_for_ad(bot, user.id, data):
        await edit_text(query, "Оплата не прошла — пост не создан.", UserIKB.back_to_menu(), "confirm_ad")
        return

    publish_at = datetime.fromisoformat(data["publish_at"])
    try:
        ad_id = await create_scheduled_ad(
            owner_telegram_id=user.id,
            category_id=data["category_id"],
            description=data["description"],
            price=data["price"],
            publish_at=publish_at,
            tag_ids=[int(tag_id) for tag_id in data.get("tags", {})],
            new_tag_names=data.get("new_tags", []),
            media=[tuple(item) for item in data.get("media", [])],
        )
    except UniqueViolationError:
        await query.message.answer(
            "У вас уже есть пост, который ждёт публикации — новый не создан.",
            reply_markup=UserIKB.back_to_menu(),
        )
        await query.answer()
        return

    await query.answer()

    if publish_at - _now() < PUBLISH_NOW_WINDOW:
        await query.message.answer("⏳ Публикую пост…")
        # publish_ad tells the user the result itself
        if not await publish_ad(ad_id):
            await query.message.answer(
                "Сейчас не получилось опубликовать пост — бот попробует ещё раз в ближайшие минуты.",
                reply_markup=UserIKB.back_to_menu(),
            )
        return

    schedule_publish(ad_id, publish_at)
    await query.message.answer(
        f"🕓 <b>Пост #{ad_id} будет опубликован {format_dt(publish_at, config.TIMEZONE)}.</b>\n\n"
        "Бот пришлёт уведомление. До публикации новый пост создать нельзя, "
        "но этот можно удалить в «🗂 Мои посты».",
        reply_markup=UserIKB.back_to_menu(),
    )
