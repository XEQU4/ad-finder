from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def cut_name(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[:limit] + "…"


def colored_ball(bool_object: bool) -> str:
    return '🟢' if bool_object else '🔴'


class UserIKB:
    """
    Class with inline keyboard functions for users.
    """

    @staticmethod
    async def start_menu() -> InlineKeyboardMarkup:
        keyboard = [
            [
                InlineKeyboardButton(text='📌 Создать пост', callback_data='ad-create'),
            ],
            [
                InlineKeyboardButton(text='📦 Моя группа фильтрации', callback_data='ad-filter-group'),
            ],
            [
                InlineKeyboardButton(text='🔎 Отфильтровать к себе', callback_data='ad-filter'),
            ],
            [
                InlineKeyboardButton(text='🔖 Справочник', callback_data='help'),
            ],
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )