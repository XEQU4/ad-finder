import contextlib
import os

from aiogram.types import BotCommand
from dotenv import load_dotenv


class Config:
    """
    Loads environment variables and stores bot configuration.

    Attributes:
        OWNER (int): Owner user ID.
        CHANNEL (int): Main channel ID.
        BOT_TOKEN (str): Telegram bot token.
        REDIS_URL (str): Redis connection string.
        REDIS_URL_SCHEDULER (str): Redis connection string (scheduler).
        POSTGRES_URL (str): Postgres connection string.
        DEFAULT_BOT_COMMANDS (list[BotCommand]): Default bot commands for admins and owner.
    """

    def __init__(self):
        load_dotenv()

        owner_raw = os.getenv("OWNER", "")
        self.OWNER = int(os.getenv("OWNER")) if owner_raw else None

        channel_raw = os.getenv("CHANNEL", "")
        self.CHANNEL: str = os.getenv("CHANNEL") if channel_raw else None

        self.BOT_TOKEN = os.getenv("BOT_TOKEN")
        self.REDIS_URL = os.getenv("REDIS_URL")
        self.REDIS_URL_SCHEDULER = os.getenv("REDIS_URL_SCHEDULER")
        self.POSTGRES_URL = os.getenv("POSTGRES_URL")

        if self.OWNER is None:
            raise ValueError("OWNER is missing in .env")

        if self.CHANNEL is None:
            raise ValueError("CHANNEL is missing in .env")
        else:
            if not self.CHANNEL.startswith('-') and not self.CHANNEL.startswith('100'):
                self.CHANNEL = '-100' + self.CHANNEL
            elif not self.CHANNEL.startswith('-') and self.CHANNEL.startswith('100'):
                self.CHANNEL = '-' + self.CHANNEL
            elif self.CHANNEL.startswith('-') and not self.CHANNEL.startswith('100'):
                self.CHANNEL = '-100' + self.CHANNEL[1:]

        if not self.BOT_TOKEN:
            raise ValueError("BOT_TOKEN is missing in .env")

        if not self.REDIS_URL:
            raise ValueError("REDIS_URL is missing in .env")

        if not self.REDIS_URL_SCHEDULER:
            raise ValueError("REDIS_URL_SCHEDULER is missing in .env")

        if not self.POSTGRES_URL:
            raise ValueError("POSTGRES_URL is missing in .env")

        self.DEFAULT_BOT_COMMANDS = [
            BotCommand(
                command="/menu",
                description="главное меню (так же можно использовать как отмену)",
            ),
        ]


config: Config = Config()
