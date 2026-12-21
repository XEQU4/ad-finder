from typing import Union

from aiogram import Bot
from aiogram.filters import Filter
from aiogram.types import Message


class Command(Filter):
    """
    Filtering commands instead of "Command()" in aiogram (due to Bot error).

    :param commands: ([str, ...] | str) List of commands or just one command.
    :param prefix: (str) Prefix of commands, default "/".

    Example:
        >> Command('start')\n
        >> Command('start', '/')\n
        >> Command(['start'])\n
        >> Command(['start', 'menu'], '/')
    """

    def __init__(self, commands: Union[list[str], str], prefix: str = "/") -> None:
        if isinstance(commands, str):
            self.commands: list[str] = [prefix + commands]
        else:
            self.commands: list[str] = [prefix + command for command in commands]

    async def __call__(self, message: Message, bot: Bot) -> bool:
        try:
            command, _, mention = message.text.split()[0].partition("@")
        except (AttributeError, IndexError):
            return False
        if command not in self.commands:
            return False
        # In groups a command can be addressed to one bot: "/addgroup@AdFinderBot"
        return not mention or mention.lower() == (await bot.me()).username.lower()
