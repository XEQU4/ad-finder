"""The owner hands the bot over to another person."""
import html
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, ChatFullInfo, Message

from app.config import config
from app.db.transfer import count_before_transfer
from app.filters.chat_filters import IsOwner
from app.keyboards.callbacks import AdminCb
from app.keyboards.user_ikb import OwnerIKB
from app.services.ownership import transfer_bot
from app.services.support import support_contact
from app.utils.fsm import Transfer
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE, IsOwner())
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsOwner())
log = logging.getLogger(__name__)


async def _reachable(bot: Bot, user_id: int) -> ChatFullInfo | None:
    """None if this person has not started the bot or has blocked it."""
    try:
        chat = await bot.get_chat(user_id)
        await bot.send_chat_action(user_id, "typing")
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.info(f"[transfer] {user_id} is not available: {e}")
        return None
    return chat


@router.callback_query(AdminCb.filter(F.action == "transfer"))
async def transfer_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Transfer.wait_owner)
    await edit_text(
        query,
        "<b>🔑 Передать бота</b>\n\n"
        "Новый владелец получит чистого бота, а вы и ваши админы потеряете к нему доступ.\n\n"
        "Попросите нового владельца написать боту /start, потом пришлите сюда его Telegram ID (только цифры).",
        OwnerIKB.back_to_admins(),
    )


@router.message(Transfer.wait_owner)
async def new_owner_message(message: Message, state: FSMContext, bot: Bot) -> None:
    text = (message.text or "").strip()
    if not (text.isascii() and text.isdecimal() and len(text) <= 15):
        await message.answer("Пришлите ID цифрами.", reply_markup=OwnerIKB.back_to_admins())
        return
    new_owner = int(text)
    if new_owner == config.OWNER:
        await message.answer("Это ваш ID, вы уже владелец.", reply_markup=OwnerIKB.back_to_admins())
        return
    chat = await _reachable(bot, new_owner)
    if not chat:
        await message.answer(
            "Бот не может написать этому человеку. Пусть он отправит боту /start, потом пришлите ID ещё раз.",
            reply_markup=OwnerIKB.back_to_admins(),
        )
        return

    counts = await count_before_transfer()
    name = html.escape(chat.full_name or "-") + (f" (@{chat.username})" if chat.username else "")
    lines = [
        "<b>🔑 Передать бота?</b>",
        f"Новый владелец: <b>{name}</b>\nID <code>{new_owner}</code>",
        "Будут удалены категории, теги, админы, пользователи, их группы и фильтры, а также все посты "
        f"(в показе {counts['active']}, ожидают {counts['waiting']}). Вышедшие посты останутся в канале, "
        "но сам бот выйдет из канала и всех групп.",
    ]
    if counts["waiting_paid"]:
        lines.append(f"⭐ За оплаченные посты, которые не успели выйти ({counts['waiting_paid']}), звёзды вернутся авторам.")
    if counts["active_paid"]:
        lines.append(
            f"⚠️ Оплаченных постов в показе: {counts['active_paid']}. Их показ в подборках закончится раньше срока, "
            "звёзды за них не вернутся. Лучше дождаться конца показа."
        )
    if config.SUPPORT and config.SUPPORT != new_owner:
        lines.append(f"Техподдержка ({await support_contact(bot)}) останется админом, новый владелец сможет её убрать.")
    lines.append("<b>Отменить передачу нельзя.</b> Вернуть бота сможет только новый владелец.")

    await state.set_state(Transfer.confirm)
    await message.answer("\n\n".join(lines), reply_markup=OwnerIKB.transfer_confirm(new_owner))


@router.callback_query(Transfer.confirm, AdminCb.filter(F.action == "transfer_ok"))
async def transfer_confirm(query: CallbackQuery, callback_data: AdminCb, state: FSMContext, bot: Bot) -> None:
    new_owner = callback_data.user_id
    await state.clear()
    chat = await _reachable(bot, new_owner)
    if not chat:
        await edit_text(query, "Новый владелец больше не доступен боту. Ничего не изменилось.", OwnerIKB.back_to_admins())
        return
    await edit_text(query, "Передаю бота…", None)
    log.info(f"[transfer] {query.from_user.id} -> {new_owner}")

    try:
        await transfer_bot(bot, chat)
    except Exception as e:
        log.exception(f"[transfer] Failed: {e}")
        if config.OWNER != new_owner:
            await query.message.answer("Не получилось передать бота, ничего не изменилось. Попробуйте позже: /menu")
            return
        await query.message.answer(
            "Бот передан, но часть старых данных могла не очиститься. Сообщите тому, кто обслуживает сервер."
        )
    else:
        await query.message.answer(
            "✅ Бот передан, у вас больше нет прав владельца.\n\n"
            "Если нужно передать и сам аккаунт бота, сделайте это в @BotFather: /mybots → бот → Transfer Ownership. "
            "Вместе с ним перейдёт и баланс звёзд. Токен не меняйте, иначе бот остановится."
        )

    text = (
        "🔑 <b>Теперь вы владелец этого бота</b>\n\n"
        "Он чистый. Чтобы начать, откройте /menu:\n"
        "1. «📣 Канал»: подключите свой канал для постов.\n"
        "2. «🗃 Категории»: добавьте категории объявлений."
    )
    if config.SUPPORT and config.SUPPORT != new_owner:
        text += (
            f"\n\n🛠 По техническим проблемам пишите: {await support_contact(bot)}\n\n"
            "Техподдержка сейчас админ бота: может проверять его работу и смотреть логи, в них есть сообщения "
            "пользователей. Оставить её или убрать, решаете вы: /menu → «👥 Админы»."
        )
    try:
        await bot.send_message(new_owner, text)
    except TelegramAPIError as e:
        log.warning(f"[transfer] Could not write to the new owner {new_owner}: {e}")
