from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.ads import count_scheduled_ads
from app.db.users import upsert_user
from app.filters.command_filter import Command
from app.handlers.groups import link_from_start
from app.keyboards.callbacks import MenuCb, StepCb
from app.keyboards.user_ikb import UserIKB
from app.redis.functions import clear_media
from app.services.roles import is_admin, is_owner
from app.utils.screen import clear_screen
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)

MENU_TEXT = (
    "<b>🏠 Меню</b>\n\n"
    "📌 Создать пост: объявление выйдет в канале.\n"
    "📦 Мои группы: куда присылать подборки.\n"
    "🔎 Подборка: отправить подходящие объявления в ваши группы."
)


async def menu(user_id: int) -> tuple[str, object]:
    keyboard = UserIKB.start_menu(await is_admin(user_id), is_owner(user_id), await count_scheduled_ads(user_id))
    return MENU_TEXT, keyboard


def help_text() -> str:
    cooldown = (
        f"Подборку можно делать раз в {config.FILTER_COOLDOWN_MINUTES} мин.\n\n" if config.FILTER_COOLDOWN_MINUTES else ""
    )
    paid = (
        f"Размещение стоит {config.POST_PRICE_STARS} ⭐ за день показа. Вопросы по оплате: /paysupport.\n\n"
        if config.POST_PRICE_STARS else ""
    )
    return (
        "<b>🔖 Как пользоваться ботом</b>\n\n"
        "<b>📌 Пост</b>\n"
        "1. Категория.\n"
        f"2. Фото или видео с описанием в подписи (до {config.MAX_MEDIA} шт.) или просто текст.\n"
        "3. Цена.\n"
        "4. Контакт: телефон или @username, можно пропустить.\n"
        f"5. Теги, до {config.MAX_TAGS}. Свои теги пишутся через пробел, как хештеги.\n"
        f"6. Время: сразу или выбрать, до {config.MAX_PUBLISH_DELAY_DAYS} дн. вперёд.\n"
        f"7. Сколько дней показывать в подборках, до {config.MAX_ACTIVE_DAYS}.\n\n"
        + paid
        + "Запланированные посты в «🕓 Ожидают»: там можно сменить время, опубликовать сразу или удалить.\n\n"
        "<b>📦 Группы</b>\n"
        "«➕ Добавить группу» добавит бота в вашу группу (вы должны быть её администратором). "
        "Бот должен быть <b>администратором</b> группы. Если бот уже в группе, напишите в ней /addgroup. "
        "У каждой группы есть выключатель Вкл / Выкл и фильтр: свой или дефолтный.\n\n"
        "<b>🔎 Подборка</b>\n"
        f"Выберите группы, и бот пришлёт туда до {config.FILTER_LIMIT} свежих объявлений по фильтру. "
        "Повторно одно объявление в группу не приходит.\n"
        + cooldown
        + "<b>🔔 Автоподборка</b> (в «📦 Мои группы») присылает новые подходящие объявления сразу после публикации.\n\n"
        "/menu: меню и отмена действия."
    )


@router.message(Command(["start", "menu", "cancel"]))
async def start_handler(message: Message, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await clear_media(message.from_user.id)
    await upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name)

    payload = message.text.split(maxsplit=1)[1] if len(message.text.split()) > 1 else ""
    if payload.startswith("g"):  # "➕ Подключить группу" pressed in a group
        await link_from_start(message, bot, payload)
        return

    text, keyboard = await menu(message.from_user.id)
    await message.answer(text, reply_markup=keyboard)


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    await message.answer(help_text(), reply_markup=UserIKB.back_to_menu())


@router.callback_query(MenuCb.filter(F.action == "main"))
async def menu_callback(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await clear_screen(bot, query.from_user.id, keep=query.message.message_id)
    await edit_text(query, *await menu(query.from_user.id))


@router.callback_query(MenuCb.filter(F.action == "help"))
async def help_callback(query: CallbackQuery) -> None:
    await edit_text(query, help_text(), UserIKB.back_to_menu())


@router.callback_query(StepCb.filter(F.step == "cancel"))
async def cancel_callback(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await clear_screen(bot, query.from_user.id, keep=query.message.message_id)
    await clear_media(query.from_user.id)
    text, keyboard = await menu(query.from_user.id)
    await edit_text(query, "Действие отменено.\n\n" + text, keyboard)


@router.callback_query(F.data == "pass")
async def pass_callback(query: CallbackQuery) -> None:
    await query.answer()
