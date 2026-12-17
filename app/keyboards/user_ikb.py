from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.keyboards.callbacks import CategoryCb, GroupCb, MenuCb, MyAdCb, PageCb, StepCb, TagCb
from app.utils.parsing import format_price, paginate

CATEGORIES_PER_PAGE = 8
TAGS_PER_PAGE = 12


def cut_name(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[:limit] + "…"


def _button(text: str, callback_data) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=callback_data.pack())


def _pager(target: str, page: int, pages: int) -> list[InlineKeyboardButton]:
    if pages <= 1:
        return []
    return [
        _button("◀️", PageCb(target=target, page=page - 1)),
        InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="pass"),
        _button("▶️", PageCb(target=target, page=page + 1)),
    ]


class UserIKB:
    """
    Class with inline keyboard functions for users.
    """

    @staticmethod
    def start_menu(is_owner: bool = False) -> InlineKeyboardMarkup:
        keyboard = [
            [_button("📌 Создать пост", MenuCb(action="create"))],
            [_button("🗂 Мои посты", MenuCb(action="my_ads"))],
            [_button("📦 Моя группа для подборок", MenuCb(action="group"))],
            [_button("🔎 Подборка в мою группу", MenuCb(action="filter"))],
        ]
        if is_owner:
            keyboard.append([_button("🗃 Управление категориями", MenuCb(action="categories"))])
        keyboard.append([_button("🔖 Справочник", MenuCb(action="help"))])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def back_to_menu() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[_button("🏠 В меню", MenuCb(action="main"))]])

    @staticmethod
    def cancel() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[_button("❌ Отменить", StepCb(step="cancel"))]])

    @staticmethod
    def categories(categories: list[dict], flow: str, page: int = 0) -> InlineKeyboardMarkup:
        items, page, pages = paginate(categories, page, CATEGORIES_PER_PAGE)

        keyboard = [
            [_button(cut_name(category["name"], 40), CategoryCb(flow=flow, category_id=category["id"]))]
            for category in items
        ]
        if pager := _pager(f"{flow}_cat", page, pages):
            keyboard.append(pager)
        keyboard.append([_button("❌ Отменить", StepCb(step="cancel"))])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def media_step() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [_button("➡️ Далее", StepCb(step="media_done"))],
            [_button("❌ Отменить", StepCb(step="cancel"))],
        ])

    @staticmethod
    def tags(
            tags: list[dict],
            selected: set[int],
            flow: str,
            page: int = 0,
            allow_new: bool = False,
    ) -> InlineKeyboardMarkup:
        items, page, pages = paginate(tags, page, TAGS_PER_PAGE)

        buttons = [
            _button(
                ("✅ " if tag["id"] in selected else "") + cut_name(tag["name"], 20),
                TagCb(flow=flow, tag_id=tag["id"], page=page),
            )
            for tag in items
        ]
        keyboard = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]

        if pager := _pager(f"{flow}_tags", page, pages):
            keyboard.append(pager)
        if allow_new:
            keyboard.append([_button("➕ Новые теги", StepCb(step="tags_new"))])
        keyboard.append([_button("➡️ Далее", StepCb(step=f"{flow}_tags_done"))])
        keyboard.append([_button("❌ Отменить", StepCb(step="cancel"))])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def new_tags_back() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[_button("◀️ К списку тегов", StepCb(step="tags_back"))]])

    @staticmethod
    def publish_time() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [_button("🚀 Сразу", StepCb(step="publish_now"))],
            [
                _button("⏰ Через час", StepCb(step="publish_1h")),
                _button("🌅 Завтра в 10:00", StepCb(step="publish_tomorrow")),
            ],
            [_button("❌ Отменить", StepCb(step="cancel"))],
        ])

    @staticmethod
    def confirm_ad() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [_button("✅ Опубликовать", StepCb(step="confirm"))],
            [_button("❌ Отменить", StepCb(step="cancel"))],
        ])

    @staticmethod
    def pending_ad(ad_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [_button("🗑 Удалить ожидающий пост", MyAdCb(action="cancel", ad_id=ad_id))],
            [_button("🏠 В меню", MenuCb(action="main"))],
        ])

    @staticmethod
    def my_ads(ads: list[dict]) -> InlineKeyboardMarkup:
        keyboard = []
        for ad in ads:
            label = f"#{ad['id']} {cut_name(ad['category_name'], 14)} · {format_price(ad['price'])}"
            if ad["status"] == "scheduled":
                keyboard.append([_button(f"🗑 {label}", MyAdCb(action="cancel", ad_id=ad["id"]))])
            else:
                keyboard.append([_button(f"⛔ {label}", MyAdCb(action="stop", ad_id=ad["id"]))])
        keyboard.append([_button("🏠 В меню", MenuCb(action="main"))])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def group_menu(add_url: str, linked: bool) -> InlineKeyboardMarkup:
        keyboard = [[InlineKeyboardButton(
            text="🔁 Привязать другую группу" if linked else "➕ Добавить бота в группу",
            url=add_url,
        )]]
        if linked:
            keyboard.append([_button("🔓 Отвязать группу", GroupCb(action="unlink"))])
        keyboard.append([_button("🏠 В меню", MenuCb(action="main"))])

        return InlineKeyboardMarkup(inline_keyboard=keyboard)

    @staticmethod
    def filter_price() -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [_button("⏭ Любая цена", StepCb(step="flt_any_price"))],
            [_button("❌ Отменить", StepCb(step="cancel"))],
        ])
