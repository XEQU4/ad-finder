from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.users import upsert_user
from app.filters.command_filter import Command
from app.keyboards.callbacks import MenuCb, StepCb
from app.keyboards.user_ikb import UserIKB
from app.redis.functions import clear_media
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

MENU_TEXT = (
    "<b>🏠 Главное меню</b>\n\n"
    "📌 <b>Создать пост</b> — объявление попадёт в общий канал-ленту.\n"
    "📦 <b>Моя группа</b> — группа, куда бот присылает подборки.\n"
    "🔎 <b>Подборка</b> — отправить в свою группу объявления по категории, тегам и цене, "
    "чтобы не листать всю ленту."
)


def help_text() -> str:
    return (
        "<b>🔖 Как пользоваться ботом</b>\n\n"
        "<b>📌 Публикация поста</b>\n"
        "1. Выберите категорию.\n"
        f"2. Отправьте фото или видео (до {config.MAX_MEDIA}) или пропустите этот шаг.\n"
        "3. Напишите текст объявления.\n"
        "4. Укажите цену — по ней работает фильтр в подборках.\n"
        f"5. Выберите теги: минимум 1, максимум {config.MAX_TAGS}. Если подходящих нет, "
        f"добавьте свои (до {config.MAX_NEW_TAGS}).\n"
        f"6. Выберите время публикации — не позже чем через {config.MAX_PUBLISH_DELAY_DAYS} дн.\n\n"
        "Пока пост ждёт публикации, новый создать нельзя: дождитесь публикации или удалите "
        "ожидающий пост в «🗂 Мои посты». После публикации пост участвует в подборках "
        f"{config.AD_ACTIVE_DAYS} дн.\n\n"
        "<b>🔎 Подборка в свою группу</b>\n"
        "1. Создайте группу и добавьте в неё бота — группа привяжется к вам автоматически.\n"
        "2. Нажмите «🔎 Подборка в мою группу», выберите категорию, теги и диапазон цены.\n"
        f"3. Бот пришлёт в группу до {config.FILTER_LIMIT} свежих объявлений, у которых есть "
        "все выбранные теги. Объявления, которые уже были в группе, повторно не приходят.\n\n"
        f"Подборку можно делать раз в {config.FILTER_COOLDOWN_HOURS} ч.\n\n"
        "/menu — главное меню и отмена текущего действия."
    )


@router.message(Command(["start", "menu", "cancel"]))
async def start_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await clear_media(message.from_user.id)
    await upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name)

    await message.answer(MENU_TEXT, reply_markup=UserIKB.start_menu(message.from_user.id == config.OWNER))


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    await message.answer(help_text(), reply_markup=UserIKB.back_to_menu())


@router.callback_query(MenuCb.filter(F.action == "main"))
async def menu_callback(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_text(query, MENU_TEXT, UserIKB.start_menu(query.from_user.id == config.OWNER), "menu_callback")


@router.callback_query(MenuCb.filter(F.action == "help"))
async def help_callback(query: CallbackQuery) -> None:
    await edit_text(query, help_text(), UserIKB.back_to_menu(), "help_callback")


@router.callback_query(StepCb.filter(F.step == "cancel"))
async def cancel_callback(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await clear_media(query.from_user.id)
    await edit_text(
        query,
        "❌ Действие отменено.\n\n" + MENU_TEXT,
        UserIKB.start_menu(query.from_user.id == config.OWNER),
        "cancel_callback",
    )


@router.callback_query(F.data == "pass")
async def pass_callback(query: CallbackQuery) -> None:
    await query.answer()
