import contextlib
import logging

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

log = logging.getLogger(__name__)


async def edit_text(
        query_message: CallbackQuery | Message,
        text: str,
        markup: InlineKeyboardMarkup | None = None,
        handler: str = "",
) -> None:
    """
    Show a screen: edit the message with the pressed button, or send a new one
    (for a text message, or when the old one can't be edited, e.g. it is a photo).
    """
    if isinstance(query_message, Message):
        await query_message.answer(text=text, reply_markup=markup)
        return

    with contextlib.suppress(TelegramBadRequest):
        await query_message.answer()

    try:
        await query_message.message.edit_text(text=text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "message is not modified" in e.message:
            return
        log.debug(f"[HANDLER:{handler}] edit_text failed, sending a new message. error={e}")
        await query_message.message.answer(text=text, reply_markup=markup)
