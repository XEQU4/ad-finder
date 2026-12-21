"""The owner and admins add categories and turn them on and off."""
import contextlib
import html

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.db.categories import create_category, get_all_categories, get_category, set_category_active
from app.filters.chat_filters import IsAdmin
from app.keyboards.callbacks import MenuCb, OwnerCatCb, PageCb
from app.keyboards.user_ikb import OwnerIKB
from app.utils.fsm import CategoryAdd
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsAdmin())

CATEGORY_MIN_LEN = 2
CATEGORY_MAX_LEN = 40

CATEGORIES_TEXT = (
    "<b>🗃 Категории</b>\n\n"
    "Зелёная категория включена: её можно выбрать в посте и в фильтре.\n"
    "Без цвета выключена: её не видно, уже опубликованные посты остаются в канале.\n\n"
    "Нажмите на категорию, чтобы включить или выключить её."
)


@router.callback_query(MenuCb.filter(F.action == "categories"))
async def categories_menu(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    categories = await get_all_categories()
    text = CATEGORIES_TEXT if categories else "<b>🗃 Категорий пока нет.</b>\n\nДобавьте первую, например «Авто»."
    await edit_text(query, text, OwnerIKB.categories_menu(categories), "categories_menu")


@router.callback_query(PageCb.filter(F.target == "own_cat"))
async def categories_page(query: CallbackQuery, callback_data: PageCb) -> None:
    categories = await get_all_categories()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=OwnerIKB.categories_menu(categories, callback_data.page))
    await query.answer()


@router.callback_query(OwnerCatCb.filter(F.action == "toggle"))
async def toggle_category(query: CallbackQuery, callback_data: OwnerCatCb) -> None:
    category = await get_category(callback_data.category_id)
    if not category:
        await query.answer("Категория не найдена", show_alert=True)
        return

    await set_category_active(category["id"], not category["is_active"])
    await query.answer(f"«{category['name']}» " + ("отключена" if category["is_active"] else "включена"))

    categories = await get_all_categories()
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(reply_markup=OwnerIKB.categories_menu(categories, callback_data.page))


@router.callback_query(OwnerCatCb.filter(F.action == "add"))
async def add_category_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CategoryAdd.wait_category_name)
    await edit_text(
        query,
        f"Напишите название новой категории (от {CATEGORY_MIN_LEN} до {CATEGORY_MAX_LEN} символов), например «Авто».",
        OwnerIKB.back_to_categories(),
        "add_category_start",
    )


@router.message(CategoryAdd.wait_category_name, F.text)
async def add_category(message: Message, state: FSMContext) -> None:
    name = " ".join(message.text.split())

    if not CATEGORY_MIN_LEN <= len(name) <= CATEGORY_MAX_LEN:
        await message.answer(f"Название должно быть от {CATEGORY_MIN_LEN} до {CATEGORY_MAX_LEN} символов.")
        return

    if await create_category(name) is None:
        await message.answer(f"Категория «{html.escape(name)}» уже есть. Напишите другое название.")
        return

    await state.clear()
    categories = await get_all_categories()
    await message.answer(
        f"✅ Категория «{html.escape(name)}» добавлена.\n\n" + CATEGORIES_TEXT,
        reply_markup=OwnerIKB.categories_menu(categories),
    )
