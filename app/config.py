import os
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram.types import BotCommand
from dotenv import load_dotenv


# A cautious limit for one invoice in Telegram Stars
MAX_INVOICE_STARS = 10_000


def normalize_chat_id(raw: str) -> int | str:
    """
    Turn a channel/supergroup ID written in any common form into the one the Bot API expects.

    "@my_channel" stays as is; "1234567890", "-1234567890" and "-1001234567890" all become -1001234567890.
    """
    raw = raw.strip()
    if raw.startswith("@"):
        return raw

    digits = raw.lstrip("-")
    if not digits.isdigit():
        raise ValueError(f"Invalid chat ID: {raw!r}")

    if not digits.startswith("100"):
        digits = "100" + digits

    return int("-" + digits)


def _int_env(name: str, default: int, minimum: int = 1) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    if not value.isdigit() or int(value) < minimum:
        raise ValueError(f"{name} must be an integer, {minimum} or more")
    return int(value)


def _ids_env(name: str) -> set[int]:
    """Telegram IDs separated by commas."""
    parts = [part.strip() for part in os.getenv(name, "").split(",") if part.strip()]
    if not all(part.isdecimal() for part in parts):
        raise ValueError(f"{name} must be Telegram IDs separated by commas")
    return {int(part) for part in parts}


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"{name} is missing in .env")
    return value


class Config:
    """
    Loads environment variables and stores bot configuration. All limits can be changed in .env:
        ADMINS                  Telegram IDs that start as admins (the owner adds more in the bot)
        SUPPORT                 Telegram ID of the tech support: an admin the owner sees and can remove
        MAX_ACTIVE_DAYS         the longest display period an author can choose
        AD_ACTIVE_DAYS          display period of old posts, created before authors could choose it
        POST_PRICE_STARS        price of one day of display in Telegram Stars (0: posts are free)
        MAX_PUBLISH_DELAY_DAYS  how far ahead a post can be scheduled
        FILTER_LIMIT            how many posts one selection sends to a group
        FILTER_COOLDOWN_MINUTES pause between selections of one user
        MAX_TAGS / MAX_NEW_TAGS how many tags a post can have / how many of them can be new
        MAX_MEDIA               photos and videos per post
        MAX_WAITING_POSTS       posts of a user waiting for publication (anti-spam; the owner and admins: no limit)
        MAX_GROUPS              groups of a user (0: no limit)
    """

    def __init__(self):
        load_dotenv()

        self.OWNER: int = int(_required("OWNER"))
        # The owner can hand the bot over in the bot: OWNER is then replaced on start (services/ownership.py)
        self.ENV_OWNER: int = self.OWNER
        # /logs never shows anything older: logs of the previous owner
        self.LOGS_SINCE: datetime | None = None
        self.ADMINS: set[int] = _ids_env("ADMINS")
        self.SUPPORT: int | None = _int_env("SUPPORT", 0) or None
        # The owner can choose another channel in the bot: CHANNEL is then replaced on start (services/channel.py)
        self.ENV_CHANNEL: int | str = normalize_chat_id(_required("CHANNEL"))
        self.CHANNEL: int | str | None = self.ENV_CHANNEL  # None: a new owner has not chosen a channel yet
        self.BOT_TOKEN: str = _required("BOT_TOKEN")
        self.POSTGRES_URL: str = _required("POSTGRES_URL")
        self.REDIS_URL: str = _required("REDIS_URL")
        self.REDIS_URL_SCHEDULER: str = _required("REDIS_URL_SCHEDULER")

        self.TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "").strip() or "Europe/Moscow")

        self.AD_ACTIVE_DAYS = _int_env("AD_ACTIVE_DAYS", 7)
        self.MAX_ACTIVE_DAYS = _int_env("MAX_ACTIVE_DAYS", 30)
        self.POST_PRICE_STARS = _int_env("POST_PRICE_STARS", 0, minimum=0)
        if self.POST_PRICE_STARS * self.MAX_ACTIVE_DAYS > MAX_INVOICE_STARS:
            raise ValueError(f"POST_PRICE_STARS * MAX_ACTIVE_DAYS must not exceed {MAX_INVOICE_STARS}")
        self.MAX_PUBLISH_DELAY_DAYS = _int_env("MAX_PUBLISH_DELAY_DAYS", 7)
        self.FILTER_LIMIT = _int_env("FILTER_LIMIT", 20)
        self.FILTER_COOLDOWN_MINUTES = _int_env("FILTER_COOLDOWN_MINUTES", 10, minimum=0)
        self.MAX_TAGS = _int_env("MAX_TAGS", 10)
        self.MAX_NEW_TAGS = _int_env("MAX_NEW_TAGS", 5)
        self.MAX_WAITING_POSTS = _int_env("MAX_WAITING_POSTS", 1)
        self.MAX_GROUPS = _int_env("MAX_GROUPS", 0, minimum=0)
        self.MAX_MEDIA = min(_int_env("MAX_MEDIA", 10), 10)  # Telegram albums hold at most 10 items

        self.DEFAULT_BOT_COMMANDS = [
            BotCommand(command="menu", description="главное меню и отмена действия"),
            BotCommand(command="addgroup", description="добавить группу"),
            BotCommand(command="help", description="как пользоваться ботом"),
        ]


config: Config = Config()
