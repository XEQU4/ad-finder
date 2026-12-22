"""
Inline keyboards. Chosen items and "on" switches are green buttons, cancel and delete are red ones
(Telegram shows button colours in recent apps; old apps still see the 🟢/🔴 marks).
"""
from datetime import datetime

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.config import config
from app.keyboards.callbacks import (
    AdminCb,
    CategoryCb,
    ChannelCb,
    DaysCb,
    FilterCb,
    GroupCb,
    MenuCb,
    MyAdCb,
    OwnerCatCb,
    PageCb,
    SelCb,
    StepCb,
    TagCb,
    TimeCb,
    WaitCb,
)
from app.utils.parsing import format_price, paginate

PER_PAGE = 10
WAITING_PER_PAGE = 5

GREEN, RED, BLUE = "success", "danger", "primary"


def cut_name(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[:limit] + "…"


def button(text: str, callback_data=None, style: str | None = None, url: str | None = None) -> InlineKeyboardButton:
    if url:
        return InlineKeyboardButton(text=text, url=url, style=style)
    data = callback_data if isinstance(callback_data, str) else callback_data.pack()
    return InlineKeyboardButton(text=text, callback_data=data, style=style)


def chosen(text: str, is_chosen: bool) -> tuple[str, str | None]:
    """Text and style of a button in a list of choices: a chosen one is green."""
    return (text, GREEN) if is_chosen else (text, None)


def switch(is_on: bool) -> tuple[str, str]:
    """An on/off button: the colour of the button shows the state."""
    return ("Вкл", GREEN) if is_on else ("Выкл", RED)


def cancel_button(text: str = "Отменить") -> InlineKeyboardButton:
    return button(text, StepCb(step="cancel"), RED)


def menu_button() -> InlineKeyboardButton:
    return button("🏠 В меню", MenuCb(action="main"))


def nav(prev_cb, center: InlineKeyboardButton | None, next_cb, page: int, pages: int) -> list[InlineKeyboardButton]:
    """◀ [center] ▶. The arrows are shown only when there is more than one page."""
    row = [button("◀️", prev_cb)] if pages > 1 else []
    if center:
        row.append(center)
    elif pages > 1:
        row.append(button(f"{page + 1}/{pages}", "pass"))
    if pages > 1:
        row.append(button("▶️", next_cb))
    return row


def markup(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


class UserIKB:
    @staticmethod
    def start_menu(is_admin: bool = False, is_owner: bool = False, waiting: int = 0) -> InlineKeyboardMarkup:
        rows = [
            [button("📌 Создать пост", MenuCb(action="create"), BLUE)],
            [
                button(f"🕓 Ожидают ({waiting})" if waiting else "🕓 Ожидают", MenuCb(action="waiting")),
                button("📢 Опубликованные", MenuCb(action="published")),
            ],
            [button("📦 Мои группы", MenuCb(action="groups")), button("🔎 Подборка", MenuCb(action="select"))],
        ]
        if is_admin:
            admin_row = [button("🗃 Категории", MenuCb(action="categories"))]
            if is_owner:
                admin_row.append(button("👥 Админы", MenuCb(action="admins")))
            rows.append(admin_row)
        if is_owner:
            rows.append([button("📣 Канал", MenuCb(action="channel"))])
        rows.append([button("🔖 Справка", MenuCb(action="help"))])
        return markup(*rows)

    @staticmethod
    def back_to_menu() -> InlineKeyboardMarkup:
        return markup([menu_button()])

    @staticmethod
    def cancel() -> InlineKeyboardMarkup:
        return markup([cancel_button()])

    @staticmethod
    def skip(step: str) -> InlineKeyboardMarkup:
        return markup([button("Пропустить", StepCb(step=step))], [cancel_button()])

    @staticmethod
    def categories(categories: list[dict], flow: str, page: int = 0, selected: int | None = None) -> InlineKeyboardMarkup:
        items, page, pages = paginate(categories, page, PER_PAGE)
        rows = []
        for category in items:
            text, style = chosen(cut_name(category["name"], 40), category["id"] == selected)
            rows.append([button(text, CategoryCb(flow=flow, category_id=category["id"]), style)])
        rows.append(nav(PageCb(target=f"{flow}_cat", page=page - 1), None, PageCb(target=f"{flow}_cat", page=page + 1), page, pages))
        rows.append([cancel_button()])
        return markup(*rows)

    @staticmethod
    def content_step(has_media: bool) -> InlineKeyboardMarkup:
        return markup([button("Продолжить", StepCb(step="content_done"), BLUE)] if has_media else [], [cancel_button()])

    @staticmethod
    def tags(tags: list[dict], selected: set[int], flow: str, page: int = 0, allow_new: bool = False) -> InlineKeyboardMarkup:
        items, page, pages = paginate(tags, page, PER_PAGE)
        buttons = []
        for tag in items:
            text, style = chosen(cut_name(tag["name"], 20), tag["id"] in selected)
            buttons.append(button(text, TagCb(flow=flow, tag_id=tag["id"], page=page), style))
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        if allow_new:
            rows.append([button("➕ Новые теги", StepCb(step="tags_new"))])
        rows.append(nav(
            TagCb(flow=flow, tag_id=0, page=page - 1),
            button("Продолжить", StepCb(step=f"{flow}_tags_done"), BLUE),
            TagCb(flow=flow, tag_id=0, page=page + 1),
            page,
            pages,
        ))
        rows.append([cancel_button()])
        return markup(*rows)

    @staticmethod
    def new_tags_back() -> InlineKeyboardMarkup:
        return markup([button("◀️ К списку тегов", StepCb(step="tags_back"))])

    @staticmethod
    def publish_time() -> InlineKeyboardMarkup:
        return markup(
            [button("🚀 Сразу", StepCb(step="publish_now"), BLUE), button("🕓 Выбрать время", StepCb(step="publish_pick"))],
            [cancel_button()],
        )

    @staticmethod
    def time_picker(done_step: str = "time_done", back: InlineKeyboardButton | None = None) -> InlineKeyboardMarkup:
        return markup(
            [button("−1 день", TimeCb(minutes=-1440)), button("+1 день", TimeCb(minutes=1440))],
            [button("−1 час", TimeCb(minutes=-60)), button("+1 час", TimeCb(minutes=60))],
            [button("−10 мин", TimeCb(minutes=-10)), button("+10 мин", TimeCb(minutes=10))],
            [button("Готово", StepCb(step=done_step), GREEN)],
            [back or cancel_button()],
        )

    @staticmethod
    def duration(max_days: int) -> InlineKeyboardMarkup:
        buttons = [button(f"{days} дн.", DaysCb(days=days)) for days in (3, 7, 14, 30) if days <= max_days]
        return markup(*(buttons[i:i + 2] for i in range(0, len(buttons), 2)), [cancel_button()])

    @staticmethod
    def confirm_ad(stars: int = 0) -> InlineKeyboardMarkup:
        return markup([
            cancel_button(),
            button(f"Верно, оплатить {stars} ⭐" if stars else "Верно", StepCb(step="confirm"), GREEN),
        ])

    @staticmethod
    def waiting_ad(ad: dict, page: int, confirm_delete: bool = False) -> InlineKeyboardMarkup:
        when = ad["publish_at"].astimezone(config.TIMEZONE).strftime("%d.%m %H:%M")
        delete = (
            button("🗑 Точно удалить?", WaitCb(action="del_ok", ad_id=ad["id"], page=page), RED)
            if confirm_delete else button("🗑 Удалить", WaitCb(action="del", ad_id=ad["id"], page=page), RED)
        )
        return markup(
            [button(f"🕓 {when}", WaitCb(action="time", ad_id=ad["id"], page=page))],
            [button("Опубликовать сейчас", WaitCb(action="now", ad_id=ad["id"], page=page), GREEN), delete],
        )

    @staticmethod
    def waiting_nav(page: int, pages: int) -> InlineKeyboardMarkup:
        return markup(nav(WaitCb(action="page", page=page - 1), menu_button(), WaitCb(action="page", page=page + 1), page, pages))

    @staticmethod
    def published(ads: list[dict], page: int, pages: int, confirm_id: int | None = None) -> InlineKeyboardMarkup:
        """🗑 asks to confirm (turns red), the second press takes the post down."""
        rows = []
        for ad in ads:
            name = f"#{ad['id']} {cut_name(ad['category_name'], 14)} · {format_price(ad['price'])}"
            delete = (
                button("🗑 Точно?", MyAdCb(action="stop_ok", ad_id=ad["id"], page=page), RED)
                if ad["id"] == confirm_id else button("🗑", MyAdCb(action="stop", ad_id=ad["id"], page=page))
            )
            rows.append([button(name, "pass"), delete])
        rows.append(nav(MyAdCb(action="page", page=page - 1), None, MyAdCb(action="page", page=page + 1), page, pages))
        rows.append([menu_button()])
        return markup(*rows)

    @staticmethod
    def groups(groups: list[dict], page: int, own_filters: set[int], auto: bool, add_url: str) -> InlineKeyboardMarkup:
        items, page, pages = paginate(groups, page, PER_PAGE)
        rows = []
        for group in items:
            text, style = switch(group["is_enabled"])
            rows.append([
                button(cut_name(group["title"] or str(group["group_id"]), 18), GroupCb(action="card", group_id=group["group_id"], page=page)),
                button(text, GroupCb(action="toggle", group_id=group["group_id"], page=page), style),
                button(
                    "🎯 Свой" if group["group_id"] in own_filters else "🎯 Дефолт",
                    FilterCb(action="show", group_id=group["group_id"]),
                ),
            ])
        rows.append(nav(
            GroupCb(action="page", page=page - 1),
            button("🔄 Обновить", GroupCb(action="refresh", page=page)),
            GroupCb(action="page", page=page + 1),
            page,
            pages,
        ))
        rows.append([button("➕ Добавить группу", url=add_url)])
        rows.append([
            button("🔔 Автоподборка: вкл" if auto else "🔕 Автоподборка: выкл", GroupCb(action="auto", page=page), GREEN if auto else None),
            button("🌐 Дефолтный фильтр", FilterCb(action="show", group_id=0)),
        ])
        rows.append([menu_button()])
        return markup(*rows)

    @staticmethod
    def group_card(group: dict, page: int, confirm_unlink: bool = False) -> InlineKeyboardMarkup:
        unlink = (
            button("Точно отвязать?", GroupCb(action="unlink_ok", group_id=group["group_id"], page=page), RED)
            if confirm_unlink else button("Отвязать", GroupCb(action="unlink", group_id=group["group_id"], page=page), RED)
        )
        text, style = switch(group["is_enabled"])
        return markup(
            [button(text, GroupCb(action="toggle", group_id=group["group_id"], page=page), style),
             button("🎯 Фильтр", FilterCb(action="show", group_id=group["group_id"]))],
            [unlink],
            [button("◀️ К группам", GroupCb(action="page", page=page))],
        )

    @staticmethod
    def filter_card(group_id: int, has_own: bool) -> InlineKeyboardMarkup:
        rows = [[button("✏️ Изменить", FilterCb(action="edit", group_id=group_id), BLUE)]]
        if group_id and has_own:
            rows.append([button("Использовать дефолтный", FilterCb(action="reset", group_id=group_id), RED)])
        rows.append([button("◀️ К группам", GroupCb(action="page"))])
        return markup(*rows)

    @staticmethod
    def filter_price() -> InlineKeyboardMarkup:
        return markup([button("Любая цена", StepCb(step="flt_any_price"), BLUE)], [cancel_button()])

    @staticmethod
    def select_groups(groups: list[dict], chosen_ids: set[int], page: int) -> InlineKeyboardMarkup:
        items, page, pages = paginate(groups, page, PER_PAGE)
        rows = []
        for group in items:
            text, style = chosen(cut_name(group["title"] or str(group["group_id"]), 40), group["group_id"] in chosen_ids)
            rows.append([button(text, SelCb(action="toggle", group_id=group["group_id"], page=page), style)])
        rows.append(nav(
            SelCb(action="page", page=page - 1),
            button("Продолжить", SelCb(action="next"), BLUE),
            SelCb(action="page", page=page + 1),
            page,
            pages,
        ))
        rows.append([cancel_button()])
        return markup(*rows)

    @staticmethod
    def select_mode() -> InlineKeyboardMarkup:
        return markup(
            [button("По фильтрам групп", SelCb(action="by_filters"), BLUE)],
            [button("Задать фильтр сейчас", SelCb(action="new"))],
            [cancel_button()],
        )

    @staticmethod
    def no_groups(add_url: str) -> InlineKeyboardMarkup:
        return markup(
            [button("➕ Добавить группу", url=add_url)],
            [button("📦 Мои группы", MenuCb(action="groups"))],
            [menu_button()],
        )


class OwnerIKB:
    @staticmethod
    def categories_menu(categories: list[dict], page: int = 0) -> InlineKeyboardMarkup:
        items, page, pages = paginate(categories, page, PER_PAGE)
        rows = []
        for category in items:
            rows.append([button(
                cut_name(category["name"], 40),
                OwnerCatCb(action="toggle", category_id=category["id"], page=page),
                GREEN if category["is_active"] else None,
            )])
        rows.append(nav(PageCb(target="own_cat", page=page - 1), None, PageCb(target="own_cat", page=page + 1), page, pages))
        rows.append([button("➕ Добавить категорию", OwnerCatCb(action="add"), BLUE)])
        rows.append([menu_button()])
        return markup(*rows)

    @staticmethod
    def back_to_categories() -> InlineKeyboardMarkup:
        return markup([button("◀️ К категориям", MenuCb(action="categories"))])

    @staticmethod
    def admins(admins: list[dict]) -> InlineKeyboardMarkup:
        rows = []
        for admin in admins:
            name = admin["first_name"] or (f"@{admin['username']}" if admin["username"] else str(admin["telegram_id"]))
            rows.append([
                button(cut_name(f"{name} · {admin['telegram_id']}", 30), "pass"),
                button("Удалить", AdminCb(action="del", user_id=admin["telegram_id"]), RED),
            ])
        rows.append([button("➕ Добавить админа", AdminCb(action="add"), BLUE)])
        rows.append([button("🔑 Передать бота", AdminCb(action="transfer"))])
        rows.append([menu_button()])
        return markup(*rows)

    @staticmethod
    def back_to_admins() -> InlineKeyboardMarkup:
        return markup([button("◀️ К админам", MenuCb(action="admins"))])

    @staticmethod
    def transfer_confirm(user_id: int) -> InlineKeyboardMarkup:
        return markup([
            button("Отменить", MenuCb(action="admins")),
            button("Передать", AdminCb(action="transfer_ok", user_id=user_id), RED),
        ])

    @staticmethod
    def channel() -> InlineKeyboardMarkup:
        return markup([button("🔄 Сменить канал", ChannelCb(action="change"), BLUE)], [menu_button()])

    @staticmethod
    def back_to_channel() -> InlineKeyboardMarkup:
        return markup([button("◀️ К каналу", MenuCb(action="channel"))])


def format_when(dt: datetime) -> str:
    return dt.astimezone(config.TIMEZONE).strftime("%d.%m.%Y %H:%M")
