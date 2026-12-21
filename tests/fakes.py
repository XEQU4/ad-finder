"""Stand-ins for Telegram and Redis used by the tests."""
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, GetChatMember, GetMe, SendMediaGroup, SendMessage, SendPhoto, SendVideo
from aiogram.types import Chat, ChatMemberLeft, ChatMemberMember, ChatMemberOwner, Message, User

BOT_USER = User(id=42, is_bot=True, first_name="AdFinder", username="adfinder_test_bot")


class FakeSession(BaseSession):
    """Records every Bot API call and returns plausible results without network access."""

    def __init__(self):
        super().__init__()
        self.requests: list = []
        self._message_id = 1000
        self.not_admins: set[int] = set()  # users who are regular members of every group
        self.bot_gone: set[int] = set()  # groups the bot was removed from

    def _message(self, chat_id) -> Message:
        self._message_id += 1
        chat_id = int(chat_id)
        chat_type = "private" if chat_id > 0 else "supergroup"
        return Message(
            message_id=self._message_id,
            date=datetime.now(timezone.utc),
            chat=Chat(id=chat_id, type=chat_type),
            from_user=BOT_USER,
        )

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)

        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, GetChatMember):
            if method.user_id == BOT_USER.id and method.chat_id in self.bot_gone:
                return ChatMemberLeft(user=BOT_USER)
            if method.user_id == BOT_USER.id:  # the bot is an admin of every group
                return ChatMemberOwner(user=BOT_USER, is_anonymous=False)
            if method.user_id in self.not_admins:
                return ChatMemberMember(user=User(id=method.user_id, is_bot=False, first_name="U"))
            return ChatMemberOwner(user=User(id=method.user_id, is_bot=False, first_name="U"), is_anonymous=False)
        if isinstance(method, SendMediaGroup):
            return [self._message(method.chat_id) for _ in method.media]
        if isinstance(method, (SendMessage, SendPhoto, SendVideo, EditMessageText)):
            return self._message(method.chat_id)
        return True

    async def stream_content(self, *args, **kwargs):
        raise NotImplementedError

    async def close(self):
        pass

    def sent(self, method_type, chat_id=None) -> list:
        return [
            r for r in self.requests
            if isinstance(r, method_type) and (chat_id is None or r.chat_id == chat_id)
        ]


def make_bot() -> tuple[Bot, FakeSession]:
    from aiogram.client.default import DefaultBotProperties

    session = FakeSession()
    return Bot("123456:TEST-token", session=session, default=DefaultBotProperties(parse_mode="HTML")), session


class FakeRedis:
    """The Redis commands app/redis/functions.py uses."""

    def __init__(self):
        self.lists: dict[str, list] = {}
        self.keys: dict[str, str] = {}

    async def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)
        return len(self.lists[key])

    async def expire(self, key, seconds):
        return True

    async def ltrim(self, key, start, end):
        self.lists[key] = self.lists.get(key, [])[start:end + 1]

    async def lrange(self, key, start, end):
        items = self.lists.get(key, [])
        return items[start:] if end == -1 else items[start:end + 1]

    async def delete(self, *keys):
        for key in keys:
            self.lists.pop(key, None)
            self.keys.pop(key, None)

    async def get(self, key):
        return self.keys.get(key)

    async def set(self, key, value, ex=None, nx=False):
        if nx and key in self.keys:
            return None
        self.keys[key] = value
        return True
