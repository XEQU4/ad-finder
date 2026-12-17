import os
from zoneinfo import ZoneInfo

from aiogram.types import BotCommand
from dotenv import load_dotenv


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


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    if not value.isdigit() or int(value) <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return int(value)


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"{name} is missing in .env")
    return value


class Config:
    """
    Loads environment variables and stores bot configuration.

    Limits from the client's brief (all can be changed in .env):
        AD_ACTIVE_DAYS          how long a published post takes part in filtering
        MAX_PUBLISH_DELAY_DAYS  how far ahead a post can be scheduled
        FILTER_LIMIT            how many posts one filtering run sends to a group
        FILTER_COOLDOWN_HOURS   pause between filtering runs of one user
        MAX_TAGS / MAX_NEW_TAGS how many tags a post can have / how many of them can be new
        MAX_MEDIA               photos and videos per post
    """

    def __init__(self):
        load_dotenv()

        self.OWNER: int = int(_required("OWNER"))
        self.CHANNEL: int | str = normalize_chat_id(_required("CHANNEL"))
        self.BOT_TOKEN: str = _required("BOT_TOKEN")
        self.POSTGRES_URL: str = _required("POSTGRES_URL")
        self.REDIS_URL: str = _required("REDIS_URL")
        self.REDIS_URL_SCHEDULER: str = _required("REDIS_URL_SCHEDULER")

        self.TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "").strip() or "Europe/Moscow")

        self.AD_ACTIVE_DAYS = _int_env("AD_ACTIVE_DAYS", 7)
        self.MAX_PUBLISH_DELAY_DAYS = _int_env("MAX_PUBLISH_DELAY_DAYS", 7)
        self.FILTER_LIMIT = _int_env("FILTER_LIMIT", 20)
        self.FILTER_COOLDOWN_HOURS = _int_env("FILTER_COOLDOWN_HOURS", 24)
        self.MAX_TAGS = _int_env("MAX_TAGS", 10)
        self.MAX_NEW_TAGS = _int_env("MAX_NEW_TAGS", 5)
        self.MAX_MEDIA = min(_int_env("MAX_MEDIA", 10), 10)  # Telegram albums hold at most 10 items

        self.DEFAULT_BOT_COMMANDS = [
            BotCommand(command="menu", description="главное меню (также отменяет текущее действие)"),
            BotCommand(command="help", description="как пользоваться ботом"),
        ]


config: Config = Config()
