import logging

from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message, InlineKeyboardMarkup, ReplyKeyboardMarkup

log = logging.getLogger(__name__)


async def edit_text(query_message: CallbackQuery | Message,
                    text: str,
                    markup: InlineKeyboardMarkup | ReplyKeyboardMarkup,
                    handler: str):
    if isinstance(query_message, CallbackQuery):
        try:
            await query_message.message.edit_text(text=text, reply_markup=markup, parse_mode=ParseMode.HTML)
        except TelegramBadRequest as e:
            log.warning(f"[HANDLER:{handler}] edit_text failed, fallback to answer. error={e}")
            if e.message == "Bad Request: message to edit not found":
                await query_message.message.answer(text=text, reply_markup=markup, parse_mode=ParseMode.HTML)
            elif e.message == ("Bad Request: message is not modified: specified new message content and "
                               "reply markup are exactly the same as a current content and reply markup "
                               "of the message"):
                await query_message.answer()
    else:
        await query_message.answer(text=text, reply_markup=markup, parse_mode=ParseMode.HTML)
