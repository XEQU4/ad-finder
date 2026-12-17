from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.keyboards.callbacks import MenuCb, OwnerCatCb, PageCb
from app.utils.parsing import paginate

CATEGORIES_PER_PAGE = 8


def cut_name(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[:limit] + "…"


def colored_ball(bool_object: bool) -> str:
    return '🟢' if bool_object else '🔴'


class OwnerIKB:
    """
    Class with inline keyboard functions for the owner.
    """

    @staticmethod
    def categories_menu(categories: list[dict], page: int = 0) -> InlineKeyboardMarkup:
        """
        Categories with on/off switches.

        :param categories: all categories from the DB
        :param page: page number
        """
        items, page, pages = paginate(categories, page, CATEGORIES_PER_PAGE)

        keyboard = [
            [InlineKeyboardButton(
                text=f"{colored_ball(category['is_active'])} {cut_name(category['name'], 40)}",
                callback_data=OwnerCatCb(action="toggle", category_id=category["id"], page=page).pack(),
            )]
            for category in items
        ]

        if pages > 1:
            keyboard.append([
                InlineKeyboardButton(text="◀️", callback_data=PageCb(target="own_cat", page=page - 1).pack()),
                InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="pass"),
                InlineKeyboardButton(text="▶️", callback_data=PageCb(target="own_cat", page=page + 1).pack()),
            ])

        keyboard.append([
            InlineKeyboardButton(text="➕ Добавить категорию", callback_data=OwnerCatCb(action="add").pack()),
        ])
        keyboard.append([
            InlineKeyboardButton(text="🏠 В меню", callback_data=MenuCb(action="main").pack()),
        ])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def back_to_categories() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="◀️ К категориям", callback_data=MenuCb(action="categories").pack()),
        ]])
