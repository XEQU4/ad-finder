"""Payment for a post with Telegram Stars."""
from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.types import Message, PreCheckoutQuery

from app.config import config
from app.filters.command_filter import Command
from app.keyboards.user_ikb import UserIKB
from app.services.payments import accept_payment, check_before_payment

router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    error = await check_before_payment(query.from_user.id, query.invoice_payload, query.total_amount)
    await query.answer(ok=error is None, error_message=error)


@router.message(F.successful_payment)
async def successful_payment(message: Message, bot: Bot) -> None:
    await accept_payment(bot, message.from_user.id, message.successful_payment)


@router.message(Command("paysupport"))
async def pay_support(message: Message) -> None:
    """Telegram requires bots that accept payments to answer this command."""
    await message.answer(
        "<b>Вопросы по оплате</b>\n\n"
        "Если пост не удалось создать или вы удалили его до публикации, звёзды возвращаются автоматически. "
        "За пост, который уже вышел в канале, звёзды не возвращаются.\n\n"
        f'По другим вопросам пишите <a href="tg://user?id={config.OWNER}">владельцу бота</a>.',
        reply_markup=UserIKB.back_to_menu(),
    )
