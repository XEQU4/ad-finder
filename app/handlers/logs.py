"""/logs: the owner and admins get the bot's recent logs as a zip archive."""
import asyncio
import logging
from datetime import datetime
from pathlib import Path

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import BufferedInputFile, Message

from app.config import config
from app.filters.chat_filters import IsAdmin
from app.filters.command_filter import Command
from app.services.log_archive import build_log_archive

log = logging.getLogger(__name__)

router = Router()
# Private chats only: logs contain users' IDs and messages
router.message.filter(F.chat.type == ChatType.PRIVATE, IsAdmin())

LOGS_DIR = Path("logs")
MAX_DAYS = 14
MAX_FILE_SIZE = 49 * 1024 * 1024  # a bot can send files up to 50 MB


@router.message(Command("logs"))
async def send_logs(message: Message) -> None:
    argument = message.text.split()[1:]
    if argument and not (argument[0].isdecimal() and 1 <= int(argument[0]) <= MAX_DAYS):
        await message.answer(f"Напишите <code>/logs</code> или число дней до {MAX_DAYS}, например <code>/logs 3</code>.")
        return
    days = int(argument[0]) if argument else 1
    log.info(f"[send_logs] Logs for {days} days requested by {message.from_user.id}")

    note = ""
    archive = await asyncio.to_thread(build_log_archive, days, LOGS_DIR)
    if archive and len(archive) > MAX_FILE_SIZE:
        note = "\n⚠️ Полный архив слишком большой, поэтому здесь только ошибки."
        archive = await asyncio.to_thread(build_log_archive, days, LOGS_DIR, "error*.log")

    if not archive:
        await message.answer("За этот срок логов нет." + note)
        return
    if len(archive) > MAX_FILE_SIZE:
        await message.answer("Архив больше 50 МБ, Telegram такой не примет. Попробуйте меньше дней.")
        return

    name = f"adfinder-logs-{datetime.now(config.TIMEZONE):%Y-%m-%d_%H-%M}.zip"
    await message.answer_document(
        BufferedInputFile(archive, filename=name),
        caption=f"🧾 Логи за {days} дн. Токены и пароли вырезаны, но внутри есть ID и сообщения "
                f"пользователей, не публикуйте архив.{note}",
    )
