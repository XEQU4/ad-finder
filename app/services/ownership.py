"""Transfer of the bot to a new owner. The new owner gets a clean bot and sees nothing of the previous one."""
import contextlib
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatFullInfo

from app.config import config
from app.db.settings import get_setting, set_setting
from app.db.transfer import dump_time, get_chats_and_ads, transfer_in_db
from app.redis.functions import forget_everything
from app.scheduler.ad_publish import cancel_jobs
from app.services.payments import finish_refunds
from app.services.posts import with_retry
from app.services.support import SETTING as SUPPORT_SETTING

log = logging.getLogger(__name__)

OWNER, ENV_OWNER, LOGS_SINCE = "owner", "env_owner", "logs_since"


async def load_owner() -> None:
    """Applies a transfer made earlier in the bot, unless OWNER in .env has been changed since then."""
    owner = await get_setting(OWNER)
    if not owner or await get_setting(ENV_OWNER) != str(config.ENV_OWNER):
        return
    config.OWNER = int(owner)
    config.ADMINS = set()
    config.CHANNEL = None  # the one from .env belongs to the previous owner; load_channel() sets the new one
    config.LOGS_SINCE = datetime.fromisoformat(await get_setting(LOGS_SINCE))
    log.info(f"[ownership] The bot was transferred, the owner is {config.OWNER}")


async def transfer_bot(bot: Bot, new_owner: ChatFullInfo) -> None:
    """
    Makes new_owner the owner, wipes the data, returns Stars for unpublished posts and leaves the old chats.
    Only the tech support stays an admin; the new owner is told about it and can remove it.

    Nothing changes if the database fails. Later steps can't undo the transfer, so their errors are only logged.
    """
    groups, ads = await get_chats_and_ads()
    old_channel = config.CHANNEL

    support = None
    if config.SUPPORT and config.SUPPORT != new_owner.id:
        support = (config.SUPPORT, None, "Техподдержка")
        with contextlib.suppress(TelegramAPIError):
            chat = await bot.get_chat(config.SUPPORT)
            support = (config.SUPPORT, chat.username, chat.first_name)

    settings = {OWNER: str(new_owner.id), ENV_OWNER: str(config.ENV_OWNER), LOGS_SINCE: dump_time(datetime.now())}
    if config.SUPPORT:
        settings[SUPPORT_SETTING] = str(config.SUPPORT)
    await transfer_in_db((new_owner.id, new_owner.username, new_owner.first_name), support, settings)
    config.OWNER = new_owner.id
    config.ADMINS = set()
    config.CHANNEL = None
    config.LOGS_SINCE = datetime.now()

    for ad_id in ads:
        try:
            cancel_jobs(ad_id)
        except Exception as e:  # the job finds no post and does nothing
            log.warning(f"[ownership] Jobs of ad {ad_id} were not removed: {e}")

    try:
        await finish_refunds(bot)
    except Exception as e:  # tried again on the next start
        log.exception(f"[ownership] Refunds are not finished: {e}")

    try:
        await forget_everything()
    except Exception as e:
        log.exception(f"[ownership] Redis was not cleared: {e}")

    for chat_id in [*groups, *([old_channel] if old_channel else [])]:
        try:
            await with_retry(lambda chat_id=chat_id: bot.leave_chat(chat_id))
        except TelegramAPIError as e:
            log.warning(f"[ownership] Could not leave chat {chat_id}: {e}")

    # /logs of the new owner starts after everything above; the next second, as log lines have no fractions
    config.LOGS_SINCE = datetime.now().replace(microsecond=0) + timedelta(seconds=1)
    await set_setting(LOGS_SINCE, dump_time(config.LOGS_SINCE))
