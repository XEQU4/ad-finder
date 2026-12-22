"""
Paid publishing with Telegram Stars. The price is POST_PRICE_STARS for each day of display; 0 makes posts free.

The draft is stored with the payment, so a paid post does not depend on the dialog state: the user can pay later,
and a payment interrupted by a restart is finished on the next start. If the post can't be created, the Stars are
returned.
"""
import logging
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import LabeledPrice, SuccessfulPayment

from app.config import config
from app.db import payments as payments_db
from app.db.categories import get_category
from app.db.ads import TooManyWaitingPosts, count_scheduled_ads
from app.services.roles import is_admin, max_waiting_posts
from app.services.publishing import create_from_draft, launch, is_later
from app.utils.notify import send_to_owner, send_to_user

log = logging.getLogger(__name__)

PAYLOAD_PREFIX = "post:"


def waiting_limit_text(limit: int | None) -> str:
    return (
        "У вас уже есть пост, который ждёт публикации. Дождитесь его или удалите в «🕓 Ожидают»."
        if limit == 1 else
        f"У вас уже {limit} постов ждут публикации. Дождитесь их или удалите лишние в «🕓 Ожидают»."
    )


async def waiting_limit_reached(user_id: int) -> bool:
    limit = await max_waiting_posts(user_id)
    return limit is not None and await count_scheduled_ads(user_id) >= limit


async def post_cost(user_id: int, active_days: int) -> int:
    """Cost in Stars. The owner and admins post for free."""
    if not config.POST_PRICE_STARS or await is_admin(user_id):
        return 0
    return config.POST_PRICE_STARS * active_days


def _payment_id(payload: str) -> int | None:
    number = payload.removeprefix(PAYLOAD_PREFIX)
    return int(number) if payload.startswith(PAYLOAD_PREFIX) and number.isdigit() else None


async def send_post_invoice(bot: Bot, user_id: int, draft: dict, stars: int) -> None:
    payment_id = await payments_db.create_payment(user_id, stars, draft)
    days = draft["active_days"]
    await bot.send_invoice(
        chat_id=user_id,
        title="Размещение объявления",
        description=f"Публикация в канале и показ в подборках: {days} дн.",
        payload=f"{PAYLOAD_PREFIX}{payment_id}",
        currency="XTR",  # Telegram Stars, no payment provider needed
        provider_token="",
        prices=[LabeledPrice(label=f"Размещение, {days} дн.", amount=stars)],
    )


async def check_before_payment(user_id: int, payload: str, stars: int) -> str | None:
    """:return: why the payment can't be accepted, or None if it can."""
    payment_id = _payment_id(payload)
    payment = await payments_db.get_payment(payment_id) if payment_id else None

    if not payment or payment["user_id"] != user_id or payment["status"] != "pending" or payment["stars"] != stars:
        return "Этот счёт уже недействителен. Создайте пост заново."
    if is_later(payment["draft"]) and await waiting_limit_reached(user_id):
        return waiting_limit_text(await max_waiting_posts(user_id))
    category = await get_category(payment["draft"]["category_id"])
    if not category or not category["is_active"]:
        return "Эта категория больше недоступна. Создайте пост заново."
    return None


async def accept_payment(bot: Bot, user_id: int, received: SuccessfulPayment) -> None:
    charge_id = received.telegram_payment_charge_id
    payment_id = _payment_id(received.invoice_payload)
    payment = await payments_db.mark_paid(payment_id, user_id, charge_id) if payment_id else None

    if payment:
        await create_paid_post(bot, payment)
        return

    known = await payments_db.get_payment(payment_id) if payment_id else None
    if known and known["charge_id"] == charge_id:
        return  # Telegram delivered the same payment again

    log.error(f"[accept_payment] Unexpected payment {received.invoice_payload} from {user_id}, returning it")
    if await _return_stars(bot, user_id, charge_id):
        await send_to_user(bot, "Этот счёт уже недействителен, поэтому звёзды возвращены.", user_id)


async def create_paid_post(bot: Bot, payment: dict) -> None:
    user_id, draft = payment["user_id"], payment["draft"]
    try:
        ad_id = await create_from_draft(user_id, draft, payment["id"])
    except TooManyWaitingPosts:
        refund = await payments_db.begin_refund(payment["id"])
        if refund and await _finish_refund(bot, refund):
            await send_to_user(bot, waiting_limit_text(await max_waiting_posts(user_id)) + " Звёзды возвращены.", user_id)
        return
    except Exception:
        log.exception(f"[create_paid_post] Post for payment {payment['id']} was not created")
        refund = await payments_db.begin_refund(payment["id"])
        if refund and await _finish_refund(bot, refund):
            await send_to_user(bot, "Не получилось создать пост, звёзды возвращены.", user_id)
        return

    await launch(bot, user_id, ad_id, datetime.fromisoformat(draft["publish_at"]))


async def refund_cancelled_ad(bot: Bot, ad_id: int) -> bool:
    """
    Return the Stars for a post deleted before publication (cancel_scheduled_ad has marked the payment).

    :return: True if there was something to return and it was returned.
    """
    payment = await payments_db.get_refund_for_ad(ad_id)
    return bool(payment) and await _finish_refund(bot, payment)


async def _finish_refund(bot: Bot, payment: dict) -> bool:
    if not await _return_stars(bot, payment["user_id"], payment["charge_id"]):
        return False
    await payments_db.mark_refunded(payment["id"])
    return True


async def finish_refunds(bot: Bot) -> None:
    for payment in await payments_db.get_payments_by_status("refunding"):
        await _finish_refund(bot, payment)


async def _return_stars(bot: Bot, user_id: int, charge_id: str) -> bool:
    try:
        await bot.refund_star_payment(user_id=user_id, telegram_payment_charge_id=charge_id)
    except TelegramAPIError as e:
        if isinstance(e, TelegramBadRequest) and "CHARGE_ALREADY_REFUNDED" in e.message:
            return True
        log.error(f"[refund] Stars were not returned to {user_id}, charge {charge_id}: {e}")
        await send_to_owner(
            bot,
            f"⚠️ Не получилось вернуть звёзды пользователю <code>{user_id}</code>.\n"
            f"ID платежа: <code>{charge_id}</code>",
        )
        await send_to_user(
            bot, "Звёзды пока не вернулись. Владелец бота уже знает об этом, подробнее: /paysupport.", user_id,
        )
        return False
    return True


async def restore_payments(bot: Bot) -> None:
    """Finish what a restart interrupted: paid posts that were not created and refunds that were not sent."""
    await finish_refunds(bot)
    for payment in await payments_db.get_payments_by_status("paid"):
        await create_paid_post(bot, payment)
