import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.types import TelegramObject

log = logging.getLogger(__name__)


class LoggerMiddleware(BaseMiddleware):
    """
    Logs incoming Telegram updates with detailed context.
    """

    async def __call__(
            self,
            handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
            event: TelegramObject,
            data: Dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        chat = data.get("event_chat")

        message = getattr(event, "message", None)
        query = getattr(event, "callback_query", None)

        text = (
            "[UPDATE]\n"
            f"\tUpdateId: {event.update_id}\n"
            f"\tChatId: {chat.id if chat else '–'}\n"
            f"\tUserId: {user.id if user else '–'}\n"
            f"\tUserFullName: {user.full_name if user else '–'}"
        )

        # MESSAGE LOGGING
        if message:
            text += f"\n\tMessageContentType: {message.content_type}"

            if message.text:
                msg_text = message.text[:400] if len(message.text) > 400 else message.text
                text += f"\n\tMessageText: {msg_text}"

            if message.photo:
                text += (
                    f"\n\tMessagePhotoId: {message.photo[-1].file_id}\n"
                    f"\tCaption: {message.caption}"
                )

            if message.video:
                text += (
                    f"\n\tMessageVideoId: {message.video.file_id}\n"
                    f"\tCaption: {message.caption}"
                )

        # CALLBACK QUERY LOGGING
        elif query:
            callback_text = (
                query.message.text if (query.message and query.message.text) else "–"
            )[:400]

            text += (
                f"\n\tCallbackQueryId: {query.id}\n"
                f"\tCallbackQueryData: {query.data}\n"
                f"\tCallbackQueryUser: {query.from_user.id}\n"
                f"\tCallbackMessageText: {callback_text}"
            )

        log.debug(text)

        return await handler(event, data)
