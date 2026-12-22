"""
The user's posts.
- Waiting for publication: 5 per page, each with its time (press to change), "publish now" and "delete".
- Published: take a post out of selections.
"""
import contextlib
import html
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.config import config
from app.db.ads import (
    cancel_scheduled_ad,
    count_scheduled_ads,
    count_user_ads,
    get_ad,
    get_scheduled_ads,
    get_user_ads,
    mark_expired,
    reschedule_ad,
)
from app.keyboards.callbacks import MenuCb, MyAdCb, StepCb, TimeCb, WaitCb
from app.keyboards.user_ikb import WAITING_PER_PAGE, UserIKB, button
from app.scheduler.ad_publish import cancel_jobs, publish_ad, schedule_publish
from app.services.payments import refund_cancelled_ad
from app.services.posts import MAX_DESCRIPTION_WITH_MEDIA, format_ad_text
from app.utils import time_pick
from app.redis.functions import remember_screen
from app.utils.fsm import Reschedule
from app.utils.screen import clear_screen
from app.utils.parsing import format_dt, format_price, parse_publish_time
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


'''------------------------------------------- Waiting for publication -------------------------------------------'''


async def _send_card(bot: Bot, chat_id: int, ad: dict, page: int) -> Message:
    """The post as it will look, with its first photo or video, and its buttons."""
    full = await get_ad(ad["id"])
    text = format_ad_text(full)
    media = full["media"]
    if len(media) > 1:
        text += f"\n\n📎 Ещё фото и видео: {len(media) - 1}"
    keyboard = UserIKB.waiting_ad(ad, page)

    if not media:
        return await bot.send_message(chat_id, text, reply_markup=keyboard)
    if len(text) > 1024:  # a caption is limited, the full text is in the channel anyway
        text = html.escape(full["description"][:MAX_DESCRIPTION_WITH_MEDIA - 100]) + "…"
    media_type, file_id = media[0]
    send = bot.send_video if media_type == "video" else bot.send_photo
    return await send(chat_id, file_id, caption=text, reply_markup=keyboard)


async def show_waiting(bot: Bot, chat_id: int, user_id: int, page: int = 0) -> None:
    await clear_screen(bot, user_id)
    total = await count_scheduled_ads(user_id)
    if not total:
        await bot.send_message(chat_id, "🕓 Постов, которые ждут публикации, нет.", reply_markup=UserIKB.back_to_menu())
        return

    pages = -(-total // WAITING_PER_PAGE)
    page %= pages
    sent = []
    for ad in await get_scheduled_ads(user_id, page * WAITING_PER_PAGE, WAITING_PER_PAGE):
        sent.append(await _send_card(bot, chat_id, ad, page))

    nav = await bot.send_message(
        chat_id,
        f"🕓 <b>Ожидают публикации: {total}</b>" + (f" · страница {page + 1} из {pages}" if pages > 1 else "")
        + "\n\nНажмите на время, чтобы его изменить.",
        reply_markup=UserIKB.waiting_nav(page, pages),
    )
    await remember_screen(user_id, [message.message_id for message in sent] + [nav.message_id])


@router.callback_query(MenuCb.filter(F.action == "waiting"))
async def waiting_menu(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await query.answer()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()
    await show_waiting(bot, query.from_user.id, query.from_user.id)


@router.callback_query(WaitCb.filter(F.action == "page"))
async def waiting_page(query: CallbackQuery, callback_data: WaitCb, bot: Bot) -> None:
    await query.answer()
    await show_waiting(bot, query.from_user.id, query.from_user.id, callback_data.page)


async def _gone(query: CallbackQuery) -> None:
    await query.answer("Этот пост уже опубликован или удалён", show_alert=True)
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()


@router.callback_query(WaitCb.filter(F.action == "now"))
async def publish_now(query: CallbackQuery, callback_data: WaitCb) -> None:
    ad = await get_ad(callback_data.ad_id)
    if not ad or ad["owner_telegram_id"] != query.from_user.id or ad["status"] != "scheduled":
        await _gone(query)
        return

    await query.answer("Публикую…")
    cancel_jobs(ad["id"])
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()
    if not await publish_ad(ad["id"]):  # publish_ad tells the author the result and retries itself
        await query.message.answer("Сейчас не получилось опубликовать. Бот попробует ещё раз через несколько минут.")


@router.callback_query(WaitCb.filter(F.action == "del"))
async def ask_delete(query: CallbackQuery, callback_data: WaitCb) -> None:
    ad = await get_ad(callback_data.ad_id)
    if not ad or ad["owner_telegram_id"] != query.from_user.id or ad["status"] != "scheduled":
        await _gone(query)
        return
    await query.answer("Нажмите ещё раз, чтобы удалить")
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=UserIKB.waiting_ad(ad, callback_data.page, confirm_delete=True))


@router.callback_query(WaitCb.filter(F.action == "del_ok"))
async def delete_ad(query: CallbackQuery, callback_data: WaitCb, bot: Bot) -> None:
    if not await cancel_scheduled_ad(callback_data.ad_id, query.from_user.id):
        await _gone(query)
        return

    cancel_jobs(callback_data.ad_id)
    refunded = await refund_cancelled_ad(bot, callback_data.ad_id)
    await query.answer("Пост удалён" + (", звёзды возвращены" if refunded else ""), show_alert=refunded)
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()


'''------------------------------------------- Changing the time -------------------------------------------'''


def _picker(ad_id: int, moment: datetime) -> tuple[str, InlineKeyboardMarkup]:
    text = time_pick.picker_text(f"<b>🕓 Новое время публикации поста #{ad_id}</b>", moment)
    return text, UserIKB.time_picker("resched_done", button("Отменить", StepCb(step="cancel"), "danger"))


@router.callback_query(WaitCb.filter(F.action == "time"))
async def change_time(query: CallbackQuery, callback_data: WaitCb, state: FSMContext) -> None:
    ad = await get_ad(callback_data.ad_id)
    if not ad or ad["owner_telegram_id"] != query.from_user.id or ad["status"] != "scheduled":
        await _gone(query)
        return

    moment = time_pick.clamp(ad["publish_at"]).replace(second=0, microsecond=0)
    await state.set_state(Reschedule.wait_time)
    await state.update_data(ad_id=ad["id"], pick_at=moment.isoformat())
    await query.answer()
    await clear_screen(query.bot, query.from_user.id)
    text, keyboard = _picker(ad["id"], moment)
    await query.message.answer(text, reply_markup=keyboard)


@router.callback_query(Reschedule.wait_time, TimeCb.filter())
async def move_time(query: CallbackQuery, callback_data: TimeCb, state: FSMContext) -> None:
    data = await state.get_data()
    moment = time_pick.shift(data["pick_at"], callback_data.minutes)
    await state.update_data(pick_at=moment.isoformat())
    await edit_text(query, *_picker(data["ad_id"], moment))


@router.message(Reschedule.wait_time, F.text)
async def typed_time(message: Message, state: FSMContext) -> None:
    moment = parse_publish_time(message.text, time_pick.now(), config.TIMEZONE)
    if moment is None:
        await message.answer("Не понял время. Напишите, например, <code>25.12 18:30</code> или <code>18:30</code>.")
        return
    moment = time_pick.clamp(moment)
    await state.update_data(pick_at=moment.isoformat())
    text, keyboard = _picker((await state.get_data())["ad_id"], moment)
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(Reschedule.wait_time, StepCb.filter(F.step == "resched_done"))
async def time_chosen(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    moment = time_pick.clamp(datetime.fromisoformat(data["pick_at"]))

    if not await reschedule_ad(data["ad_id"], query.from_user.id, moment):
        await edit_text(query, "Этот пост уже опубликован или удалён.", UserIKB.back_to_menu())
        return

    schedule_publish(data["ad_id"], moment)
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()
    await query.message.answer(f"🕓 Пост #{data['ad_id']} выйдет {format_dt(moment, config.TIMEZONE)}.")
    await show_waiting(query.bot, query.from_user.id, query.from_user.id)


'''------------------------------------------------ Published ------------------------------------------------'''


@router.callback_query(MenuCb.filter(F.action == "published"))
async def published_menu(query: CallbackQuery, bot: Bot) -> None:
    await clear_screen(bot, query.from_user.id, keep=query.message.message_id)
    await published(query)


PUBLISHED_PER_PAGE = 10


async def published(query: CallbackQuery, page: int = 0, confirm_id: int | None = None) -> None:
    total = await count_user_ads(query.from_user.id)
    if not total:
        await edit_text(query, "📢 Опубликованных постов, которые сейчас в подборках, нет.", UserIKB.back_to_menu())
        return

    pages = -(-total // PUBLISHED_PER_PAGE)
    page %= pages
    ads = await get_user_ads(query.from_user.id, PUBLISHED_PER_PAGE, page * PUBLISHED_PER_PAGE)

    lines = [f"<b>📢 Опубликованные посты: {total}</b>" + (f" · страница {page + 1} из {pages}" if pages > 1 else "") + "\n"]
    for ad in ads:
        lines.append(
            f"<b>#{ad['id']}</b> {html.escape(ad['category_name'])} · {format_price(ad['price'])}\n"
            f"В подборках до {format_dt(ad['expires_at'], config.TIMEZONE)}\n"
        )
    lines.append(
        "🗑 справа снимает пост с показа, вторым нажатием подтвердите. "
        "Из канала он тоже удалится, если вышел меньше 48 часов назад."
    )
    await edit_text(query, "\n".join(lines), UserIKB.published(ads, page, pages, confirm_id))


@router.callback_query(MyAdCb.filter(F.action == "page"))
async def published_page(query: CallbackQuery, callback_data: MyAdCb) -> None:
    await published(query, callback_data.page)


@router.callback_query(MyAdCb.filter(F.action == "stop"))
async def ask_stop(query: CallbackQuery, callback_data: MyAdCb) -> None:
    with contextlib.suppress(TelegramBadRequest):
        await query.answer("Нажмите ещё раз, чтобы снять пост")
    await published(query, callback_data.page, confirm_id=callback_data.ad_id)


@router.callback_query(MyAdCb.filter(F.action == "stop_ok"))
async def stop_ad(query: CallbackQuery, callback_data: MyAdCb, bot: Bot) -> None:
    ad = await get_ad(callback_data.ad_id)
    if not ad or not await mark_expired(callback_data.ad_id, query.from_user.id):
        await query.answer("Пост уже снят с показа", show_alert=True)
        await published(query, callback_data.page)
        return

    cancel_jobs(callback_data.ad_id)
    deleted = False
    if ad["channel_message_id"]:
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            # Posts published before all IDs were stored have only the first one
            ids = ad["channel_message_ids"] or [ad["channel_message_id"]]
            deleted = await bot.delete_messages(ad["channel_id"] or config.ENV_CHANNEL, ids)

    await query.answer("Пост снят с показа" + (" и удалён из канала" if deleted else ""), show_alert=True)
    await published(query, callback_data.page)
