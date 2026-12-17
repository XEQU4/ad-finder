from aiogram.types import KeyboardButton, KeyboardButtonRequestChat, ReplyKeyboardMarkup

CHOOSE_GROUP_REQUEST_ID = 1
CANCEL_TEXT = "❌ Отмена"


class UserRKB:
    """
    Class with reply keyboard functions for users.
    """

    @staticmethod
    def choose_group() -> ReplyKeyboardMarkup:
        """Telegram shows the user's groups where the bot is a member; the chosen one comes back as chat_shared."""
        return ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(
                    text="📎 Выбрать группу",
                    request_chat=KeyboardButtonRequestChat(
                        request_id=CHOOSE_GROUP_REQUEST_ID,
                        chat_is_channel=False,
                        bot_is_member=True,
                        request_title=True,
                    ),
                )],
                [KeyboardButton(text=CANCEL_TEXT)],
            ],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
