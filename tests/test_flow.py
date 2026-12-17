"""
End-to-end run of the bot: real updates go through the aiogram dispatcher and the routers,
PostgreSQL is real (TEST_POSTGRES_URL), Telegram and Redis are faked, the scheduler is replaced
with a dictionary.
"""
import asyncio
import functools
import itertools
import os
from datetime import datetime, timezone

import pytest
from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import DeleteMessages, SendMediaGroup, SendMessage
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatShared,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    PhotoSize,
    Update,
    User,
    Video,
)

from app.config import config
from app.db import ads as ads_db
from app.db import groups as groups_db
from app.db.create_tables import create_tables
from app.db.pool import db
from app.handlers import ad_create, ad_filter, connect_routers
from app.keyboards.callbacks import CategoryCb, GroupCb, MenuCb, MyAdCb, OwnerCatCb, StepCb, TagCb
from app.redis import functions as redis_functions
from app.scheduler import ad_publish
from app.services import posts
from tests.fakes import BOT_USER, FakeRedis, make_bot

TEST_URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_POSTGRES_URL is not set")

OWNER = config.OWNER
SELLER = 10
CLIENT = 20
GROUP_ID = -1009000

_update_ids = itertools.count(1)


class Telegram:
    """Sends updates to the dispatcher on behalf of users."""

    def __init__(self, dp, bot, session):
        self.dp, self.bot, self.session = dp, bot, session

    async def _feed(self, **update):
        # Raw JSON, as Telegram sends it: aiogram then binds every object to the bot
        raw = Update(update_id=next(_update_ids), **update).model_dump(mode="json", exclude_none=True)
        await self.dp.feed_raw_update(self.bot, raw)

    @staticmethod
    def _user(user_id):
        return User(id=user_id, is_bot=False, first_name=f"User{user_id}", username=f"user{user_id}")

    def _message(self, user_id, **fields):
        return Message(
            message_id=next(_update_ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=self._user(user_id),
            **fields,
        )

    async def text(self, user_id, text):
        await self._feed(message=self._message(user_id, text=text))

    async def photo(self, user_id, file_id, album=None):
        photo = [PhotoSize(file_id=file_id, file_unique_id=file_id, width=10, height=10)]
        await self._feed(message=self._message(user_id, photo=photo, media_group_id=album))

    async def video(self, user_id, file_id):
        video = Video(file_id=file_id, file_unique_id=file_id, width=10, height=10, duration=1)
        await self._feed(message=self._message(user_id, video=video))

    async def press(self, user_id, callback_data):
        menu = Message(
            message_id=next(_update_ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=BOT_USER,
            text="menu",
        )
        data = callback_data if isinstance(callback_data, str) else callback_data.pack()
        await self._feed(callback_query=CallbackQuery(
            id=str(next(_update_ids)), from_user=self._user(user_id), chat_instance="x", data=data, message=menu,
        ))

    async def choose_group(self, user_id, group_id, title):
        await self._feed(message=self._message(
            user_id, chat_shared=ChatShared(request_id=1, chat_id=group_id, title=title),
        ))

    async def add_bot_to_group(self, user_id, group_id, title, anonymous=False):
        adder = User(id=1087968824, is_bot=True, first_name="Group") if anonymous else self._user(user_id)
        await self._feed(my_chat_member=ChatMemberUpdated(
            chat=Chat(id=group_id, type="supergroup", title=title),
            from_user=adder,
            date=datetime.now(timezone.utc),
            old_chat_member=ChatMemberLeft(user=BOT_USER),
            new_chat_member=ChatMemberMember(user=BOT_USER),
        ))

    def texts_to(self, chat_id) -> list[str]:
        return [r.text for r in self.session.requests if getattr(r, "chat_id", None) == chat_id and getattr(r, "text", None)]

    def last_text_to(self, chat_id) -> str:
        return self.texts_to(chat_id)[-1]


@functools.cache
def _dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    asyncio.run(connect_routers.connect_routers(dp))
    return dp


def test_routers_are_connected():
    assert len(_dispatcher().sub_routers) == 7


@pytest.fixture
def tg(monkeypatch):
    bot, session = make_bot()
    monkeypatch.setattr(redis_functions, "redis_client", FakeRedis())
    monkeypatch.setattr(ad_publish, "bot", bot)

    # Scheduler -> plain dictionaries
    jobs, cooldowns = {}, {}
    monkeypatch.setattr(ad_create, "schedule_publish", lambda ad_id, run_at: jobs.__setitem__(("publish", ad_id), run_at))
    monkeypatch.setattr(ad_publish, "schedule_publish", lambda ad_id, run_at: jobs.__setitem__(("publish", ad_id), run_at))
    monkeypatch.setattr(ad_publish, "schedule_expire", lambda ad_id, run_at: jobs.__setitem__(("expire", ad_id), run_at))
    monkeypatch.setattr("app.handlers.my_ads.cancel_jobs", lambda ad_id: [jobs.pop((k, ad_id), None) for k in ("publish", "expire")])
    monkeypatch.setattr(ad_filter, "filter_cooldown_until", cooldowns.get)
    monkeypatch.setattr(ad_filter, "start_filter_cooldown", lambda user_id: cooldowns.__setitem__(user_id, datetime(2030, 1, 1, tzinfo=timezone.utc)))
    monkeypatch.setattr(ad_filter, "reset_filter_cooldown", lambda user_id: cooldowns.pop(user_id, None))
    monkeypatch.setattr(ad_filter, "send_ads_to_group", functools.partial(posts.send_ads_to_group, delay=0))

    telegram = Telegram(_dispatcher(), bot, session)
    telegram.jobs = jobs
    return telegram


def run(scenario):
    async def wrapper():
        db._dsn = TEST_URL
        await db.connect()
        try:
            pool = await db.get_pool()
            await pool.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await create_tables()
            await scenario()
            await asyncio.gather(*ad_filter._deliveries)
        finally:
            await db.disconnect()

    asyncio.run(wrapper())


def test_full_flow(tg):
    async def scenario():
        # --- The owner creates a category ---
        await tg.text(OWNER, "/start")
        await tg.press(OWNER, MenuCb(action="categories"))
        await tg.press(OWNER, OwnerCatCb(action="add"))
        await tg.text(OWNER, "Авто")
        assert "Категория «Авто» добавлена" in tg.last_text_to(OWNER)
        await tg.text(OWNER, "/menu")
        await tg.press(OWNER, MenuCb(action="categories"))
        await tg.press(OWNER, OwnerCatCb(action="add"))
        await tg.text(OWNER, "авто")
        assert "уже есть" in tg.last_text_to(OWNER)

        pool = await db.get_pool()
        auto = await pool.fetchval("SELECT id FROM categories WHERE name = 'Авто'")

        # --- A seller creates a post that is published right away ---
        await tg.text(SELLER, "/start")
        await tg.press(SELLER, MenuCb(action="create"))
        await tg.press(SELLER, CategoryCb(flow="ad", category_id=auto))
        await tg.photo(SELLER, "photo-1", album="album-1")
        await tg.photo(SELLER, "photo-2", album="album-1")
        await tg.video(SELLER, "video-1")
        acks = [t for t in tg.texts_to(SELLER) if t.startswith("📎 Добавлено")]
        assert len(acks) == 2  # one answer per album

        await tg.press(SELLER, StepCb(step="media_done"))
        await tg.text(SELLER, "коротко")
        assert "слишком короткий" in tg.last_text_to(SELLER)
        await tg.text(SELLER, "Toyota Camry 2018, один владелец, Алматы. Пишите в личку.")
        await tg.text(SELLER, "дорого")
        assert "Не понял цену" in tg.last_text_to(SELLER)
        await tg.text(SELLER, "1 500 000")

        await tg.press(SELLER, StepCb(step="ad_tags_done"))  # no tags yet -> alert, still on this step
        await tg.press(SELLER, StepCb(step="tags_new"))
        await tg.text(SELLER, "красное, Легковое авто")
        await tg.press(SELLER, StepCb(step="ad_tags_done"))
        await tg.press(SELLER, StepCb(step="publish_now"))

        preview = tg.session.sent(SendMediaGroup, SELLER)
        assert len(preview) == 1 and len(preview[0].media) == 3
        assert "#красное #легковое_авто" in preview[0].media[0].caption

        await tg.press(SELLER, StepCb(step="confirm"))
        published = tg.session.sent(SendMediaGroup, config.CHANNEL)
        assert len(published) == 1 and [m.media for m in published[0].media] == ["photo-1", "photo-2", "video-1"]

        first = (await ads_db.get_user_ads(SELLER))[0]
        assert first["status"] == "active" and first["price"] == 1_500_000
        assert ("expire", first["id"]) in tg.jobs
        assert "Ваш пост" in tg.last_text_to(SELLER) and "опубликован" in tg.last_text_to(SELLER)

        # --- A second post is scheduled for later; a third one is refused while it waits ---
        await tg.press(SELLER, MenuCb(action="create"))
        await tg.press(SELLER, CategoryCb(flow="ad", category_id=auto))
        await tg.press(SELLER, StepCb(step="media_done"))
        await tg.text(SELLER, "Велосипед почти новый, без медиа.")
        await tg.text(SELLER, "30000")
        red = (await pool.fetchrow("SELECT id FROM tags WHERE name = 'красное'"))["id"]
        await tg.press(SELLER, TagCb(flow="ad", tag_id=red, page=0))
        await tg.press(SELLER, StepCb(step="ad_tags_done"))
        await tg.press(SELLER, StepCb(step="publish_1h"))
        await tg.press(SELLER, StepCb(step="confirm"))

        waiting = await ads_db.get_scheduled_ad(SELLER)
        assert waiting and ("publish", waiting["id"]) in tg.jobs
        assert len(tg.session.sent(SendMediaGroup, config.CHANNEL)) == 1  # not published yet

        await tg.press(SELLER, MenuCb(action="create"))
        assert "уже есть пост, который ждёт публикации" in tg.last_text_to(SELLER)

        # --- A client links a group and asks for a selection ---
        await tg.text(CLIENT, "/start")
        await tg.press(CLIENT, MenuCb(action="filter"))
        assert "Сначала привяжите группу" in tg.last_text_to(CLIENT)

        # Added by an anonymous admin: not linked, the group gets instructions instead
        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Моя лента", anonymous=True)
        assert await groups_db.get_group(GROUP_ID) is None
        assert "Выбрать группу" in tg.last_text_to(GROUP_ID)

        # Linked by choosing it in the bot
        await tg.press(CLIENT, MenuCb(action="group"))
        await tg.choose_group(CLIENT, GROUP_ID, "Моя лента")
        assert (await groups_db.get_user_group(CLIENT))["group_id"] == GROUP_ID
        assert any("Группа «Моя лента» привязана" in t for t in tg.texts_to(CLIENT))

        # Adding the bot as a regular admin links the group too
        await tg.add_bot_to_group(CLIENT, -1009001, "Вторая лента")
        assert (await groups_db.get_user_group(CLIENT))["group_id"] == -1009001
        await tg.choose_group(CLIENT, GROUP_ID, "Моя лента")
        assert (await groups_db.get_user_group(CLIENT))["group_id"] == GROUP_ID

        # A regular member cannot take the group: neither by choosing it nor by adding the bot again
        tg.session.not_admins.add(SELLER)
        await tg.choose_group(SELLER, GROUP_ID, "Моя лента")
        assert "только её администратор" in tg.last_text_to(SELLER)
        await tg.add_bot_to_group(SELLER, GROUP_ID, "Моя лента")
        assert "только её администратор" in tg.last_text_to(GROUP_ID)
        assert (await groups_db.get_group(GROUP_ID))["owner_telegram_id"] == CLIENT
        tg.session.not_admins.clear()

        await tg.press(CLIENT, MenuCb(action="filter"))
        await tg.press(CLIENT, CategoryCb(flow="flt", category_id=auto))
        await tg.press(CLIENT, TagCb(flow="flt", tag_id=red, page=0))
        await tg.press(CLIENT, StepCb(step="flt_tags_done"))
        await tg.text(CLIENT, "до 2 000 000")
        await asyncio.gather(*ad_filter._deliveries)

        delivered = tg.session.sent(SendMediaGroup, GROUP_ID)
        assert len(delivered) == 1 and "Toyota Camry" in delivered[0].media[0].caption
        assert "Подборка отправлена" in tg.last_text_to(CLIENT)

        # The cooldown is on now
        await tg.press(CLIENT, MenuCb(action="filter"))
        assert "Следующая подборка будет доступна" in tg.last_text_to(CLIENT)

        # --- The seller cancels the waiting post and takes the published one out of filtering ---
        await tg.press(SELLER, MyAdCb(action="cancel_ok", ad_id=waiting["id"]))
        assert await ads_db.get_scheduled_ad(SELLER) is None
        assert ("publish", waiting["id"]) not in tg.jobs

        await tg.press(SELLER, MyAdCb(action="stop_ok", ad_id=first["id"]))
        assert (await ads_db.get_ad(first["id"]))["status"] == "expired"
        deleted = tg.session.sent(DeleteMessages)
        assert len(deleted) == 1 and len(deleted[0].message_ids) == 3

        # --- Unlinking the group ---
        await tg.press(CLIENT, GroupCb(action="unlink"))
        assert await groups_db.get_user_group(CLIENT) is None

        # Nothing went to the fallback "unknown message" handler by mistake
        for chat in (OWNER, SELLER, CLIENT):
            assert not any("Не понял сообщение" in t for t in tg.texts_to(chat)), chat
        assert not tg.session.sent(SendMessage, config.CHANNEL)

    run(scenario)
