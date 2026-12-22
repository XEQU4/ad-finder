"""The owner adds and removes admins: people who manage categories, get /logs and post for free."""
import html

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.config import config
from app.db.users import add_admin, get_admins, remove_admin
from app.filters.chat_filters import IsOwner
from app.keyboards.callbacks import AdminCb, MenuCb
from app.keyboards.user_ikb import OwnerIKB
from app.services.support import support_contact
from app.utils.fsm import AdminAdd
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE, IsOwner())
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsOwner())


async def admins_screen(bot: Bot) -> tuple[str, object]:
    admins = await get_admins()
    text = (
        "<b>👥 Админы</b>\n\n"
        "Админы публикуют посты бесплатно и могут держать в ожидании сколько угодно постов "
        "(у обычных пользователей 1). Ещё они управляют категориями и получают логи (/logs).\n\n"
        f"Вы владелец бота (ID <code>{config.OWNER}</code>), у вас все права всегда.\n\n"
        + (f"Админов: {len(admins)}." if admins else "Других админов пока нет.")
    )
    if config.ADMINS - {config.OWNER}:
        text += "\n\nАдмины из ADMINS в .env добавляются заново при каждом запуске."
    if config.SUPPORT in {admin["telegram_id"] for admin in admins}:
        text += (
            f"\n\n🛠 Техподдержка: {await support_contact(bot)} (ID <code>{config.SUPPORT}</code>). "
            "Если удалить, доступа не останется."
        )
    return text, OwnerIKB.admins(admins)


@router.callback_query(MenuCb.filter(F.action == "admins"))
async def admins_menu(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await edit_text(query, *await admins_screen(bot))


@router.callback_query(AdminCb.filter(F.action == "add"))
async def add_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminAdd.wait_user)
    await edit_text(
        query,
        "Пришлите Telegram ID человека (только цифры) или перешлите сюда любое его сообщение.\n\n"
        "Свой ID человек может узнать, например, у @userinfobot.",
        OwnerIKB.back_to_admins(),
    )


@router.message(AdminAdd.wait_user)
async def add_admin_message(message: Message, state: FSMContext, bot: Bot) -> None:
    origin = message.forward_origin
    if origin is not None:
        user = getattr(origin, "sender_user", None)
        if user is None:
            await message.answer(
                "Этот человек скрыл аккаунт при пересылке. Пришлите его ID цифрами.", reply_markup=OwnerIKB.back_to_admins(),
            )
            return
        user_id, name = user.id, user.full_name
    elif message.text and message.text.strip().isdecimal():
        user_id, name = int(message.text.strip()), message.text.strip()
    else:
        await message.answer("Пришлите ID цифрами или перешлите сообщение человека.", reply_markup=OwnerIKB.back_to_admins())
        return

    await state.clear()
    if user_id == config.OWNER:
        note = "Это вы, у владельца все права и так есть."
    elif await add_admin(user_id, message.from_user.id):
        note = f"✅ {html.escape(name)} теперь админ."
    else:
        note = f"{html.escape(name)} уже админ."
    text, keyboard = await admins_screen(bot)
    await message.answer(f"{note}\n\n{text}", reply_markup=keyboard)


@router.callback_query(AdminCb.filter(F.action == "del"))
async def delete_admin(query: CallbackQuery, callback_data: AdminCb, bot: Bot) -> None:
    if callback_data.user_id in config.ADMINS:
        await query.answer("Этот админ задан в .env (ADMINS): уберите его оттуда и перезапустите бота", show_alert=True)
        return
    await remove_admin(callback_data.user_id)
    await query.answer("Админ удалён")
    await edit_text(query, *await admins_screen(bot))
