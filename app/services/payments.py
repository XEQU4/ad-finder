"""
Place for paid publishing.

The client planned to connect payments later (Robokassa / YooMoney, after signing a contract with them).
Until then every post is free: `pay_for_ad` always allows publishing.

To add payments, replace the body of `pay_for_ad`: send an invoice (`bot.send_invoice` with the provider
token, or a payment link), wait for `successful_payment` / the provider's callback and only then create
the post. The handler that calls it is `app/handlers/ad_create.py::confirm_ad`.
"""
from aiogram import Bot

PAYMENTS_ENABLED = False


async def pay_for_ad(bot: Bot, user_id: int, draft: dict) -> bool:
    """
    :param draft: the post being created (category, description, price, tags, media, publish time).
    :return: True if the post may be published.
    """
    return True
