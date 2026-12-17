"""The user's own posts: delete a waiting one or take an active one out of filtering."""
import contextlib
import html

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.config import config
from app.db.ads import cancel_scheduled_ad, get_ad, get_user_ads, mark_expired
from app.keyboards.callbacks import MenuCb, MyAdCb
from app.keyboards.user_ikb import UserIKB
from app.scheduler.ad_publish import cancel_jobs
from app.utils.parsing import format_dt, format_price
from app.utils.text import edit_text

router = Router()
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)


@router.callback_query(MenuCb.filter(F.action == "my_ads"))
async def my_ads(query: CallbackQuery) -> None:
    ads = await get_user_ads(query.from_user.id)

    if not ads:
        await edit_text(query, "У вас пока нет активных постов.", UserIKB.back_to_menu(), "my_ads")
        return

    lines = ["<b>🗂 Мои посты</b>\n"]
    for ad in ads:
        if ad["status"] == "scheduled":
            status = f"🕓 ждёт публикации {format_dt(ad['publish_at'], config.TIMEZONE)}"
        else:
            status = f"🟢 в подборках до {format_dt(ad['expires_at'], config.TIMEZONE)}"
        lines.append(
            f"<b>#{ad['id']}</b> {html.escape(ad['category_name'])} · {format_price(ad['price'])}\n{status}\n"
        )
    lines.append("🗑 — удалить ожидающий пост, ⛔ — снять опубликованный с показа.")

    await edit_text(query, "\n".join(lines), UserIKB.my_ads(ads), "my_ads")


@router.callback_query(MyAdCb.filter(F.action.in_({"cancel", "stop"})))
async def ask_confirmation(query: CallbackQuery, callback_data: MyAdCb) -> None:
    if callback_data.action == "cancel":
        text = f"Удалить пост #{callback_data.ad_id}? Он ещё не опубликован, и его не будет в канале."
        button = "🗑 Удалить"
    else:
        text = (
            f"Снять пост #{callback_data.ad_id} с показа? Он перестанет попадать в подборки. "
            "Из канала он тоже будет удалён, если опубликован меньше 48 часов назад "
            "(более старые сообщения Telegram удалять ботам не даёт)."
        )
        button = "⛔ Снять"

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=button,
            callback_data=MyAdCb(action=f"{callback_data.action}_ok", ad_id=callback_data.ad_id).pack(),
        )],
        [InlineKeyboardButton(text="◀️ Назад", callback_data=MenuCb(action="my_ads").pack())],
    ])
    await edit_text(query, text, markup, "ask_confirmation")


@router.callback_query(MyAdCb.filter(F.action == "cancel_ok"))
async def cancel_ad(query: CallbackQuery, callback_data: MyAdCb) -> None:
    if await cancel_scheduled_ad(callback_data.ad_id, query.from_user.id):
        cancel_jobs(callback_data.ad_id)
        await query.answer("Пост удалён. Теперь можно создать новый.", show_alert=True)
    else:
        await query.answer("Пост уже опубликован или удалён.", show_alert=True)

    await my_ads(query)


@router.callback_query(MyAdCb.filter(F.action == "stop_ok"))
async def stop_ad(query: CallbackQuery, callback_data: MyAdCb, bot: Bot) -> None:
    ad = await get_ad(callback_data.ad_id)

    if not ad or not await mark_expired(callback_data.ad_id, query.from_user.id):
        await query.answer("Пост уже снят с показа.", show_alert=True)
        await my_ads(query)
        return

    cancel_jobs(callback_data.ad_id)

    deleted = False
    if ad["channel_message_id"]:
        with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError):
            # An album: the first message ID is stored, the rest follow it
            count = max(1, len(ad["media"]))
            ids = list(range(ad["channel_message_id"], ad["channel_message_id"] + count))
            deleted = await bot.delete_messages(config.CHANNEL, ids)

    await query.answer(
        "Пост снят с показа" + (" и удалён из канала." if deleted else "."),
        show_alert=True,
    )
    await my_ads(query)
