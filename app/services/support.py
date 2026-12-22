"""Tech support (SUPPORT in .env): an ordinary admin everyone can see. The owner may remove it at any time."""
import contextlib

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.config import config
from app.db.settings import get_setting, set_setting
from app.db.users import add_admin

SETTING = "support_added"


async def seed_support() -> None:
    """Added once: if the owner removes it, it does not come back on the next start."""
    if not config.SUPPORT or config.SUPPORT == config.OWNER or await get_setting(SETTING) == str(config.SUPPORT):
        return
    await add_admin(config.SUPPORT, None)
    await set_setting(SETTING, str(config.SUPPORT))


async def support_contact(bot: Bot) -> str:
    """HTML mention of the tech support."""
    with contextlib.suppress(TelegramAPIError):
        chat = await bot.get_chat(config.SUPPORT)
        if chat.username:
            return f"@{chat.username}"
    return f'<a href="tg://user?id={config.SUPPORT}">техподдержка</a>'
