"""The owner sees and changes the channel posts are published to."""
import html

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, ChatFullInfo, Message, MessageOriginChannel

from app.config import config
from app.filters.chat_filters import IsOwner
from app.keyboards.callbacks import ChannelCb, MenuCb
from app.keyboards.user_ikb import OwnerIKB
from app.services.channel import ChannelError, change_channel, check_channel, parse_channel
from app.utils.fsm import ChannelEdit
from app.utils.text import edit_text

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE, IsOwner())
router.callback_query.filter(F.message.chat.type == ChatType.PRIVATE, IsOwner())


def _name(chat: ChatFullInfo) -> str:
    title = f"<b>{html.escape(chat.title or str(chat.id))}</b>"
    return f"{title} (@{chat.username})" if chat.username else title


async def channel_screen(bot: Bot) -> tuple[str, object]:
    try:
        if config.CHANNEL is None:
            status = "Канал пока не подключён, поэтому посты создавать нельзя."
        else:
            chat = await check_channel(bot, config.CHANNEL)
            status = f"Посты выходят в канале {_name(chat)}."
    except ChannelError as e:
        status = f"⚠️ Сейчас: <code>{html.escape(str(config.CHANNEL))}</code>\n{e}"
    text = (
        f"<b>📣 Канал</b>\n\n{status}\n\n"
        "После смены новые и ожидающие посты выйдут в новом канале. Уже опубликованные останутся в старом."
    )
    return text, OwnerIKB.channel()


@router.callback_query(MenuCb.filter(F.action == "channel"))
async def channel_menu(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await state.clear()
    await edit_text(query, *await channel_screen(bot))


@router.callback_query(ChannelCb.filter(F.action == "change"))
async def change_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ChannelEdit.wait_channel)
    await edit_text(
        query,
        "1. Добавьте бота в новый канал администратором с правом публикации.\n"
        "2. Пришлите сюда @username канала, ссылку на него или перешлите любой его пост.\n\n"
        "Для закрытого канала удобнее переслать пост.",
        OwnerIKB.back_to_channel(),
    )


@router.message(ChannelEdit.wait_channel)
async def change_message(message: Message, state: FSMContext, bot: Bot) -> None:
    if isinstance(message.forward_origin, MessageOriginChannel):
        chat_id = message.forward_origin.chat.id
    else:
        chat_id = parse_channel(message.text or "")
    if chat_id is None:
        await message.answer(
            "Не понял адрес. Пришлите @username или ссылку вида t.me/channel, либо перешлите пост из канала.",
            reply_markup=OwnerIKB.back_to_channel(),
        )
        return

    try:
        chat = await change_channel(bot, chat_id)
    except ChannelError as e:
        await message.answer(f"{e}\n\nКанал не изменён. Можно прислать адрес ещё раз.", reply_markup=OwnerIKB.back_to_channel())
        return

    await state.clear()
    await message.answer(f"✅ Теперь посты выходят в канале {_name(chat)}.", reply_markup=OwnerIKB.back_to_channel())
